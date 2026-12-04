"""Bounded, incremental model/tool orchestration with in-memory context."""

import json
from contextlib import nullcontext
from time import monotonic

from .backends import ModelEvent, _merge_usage, native_turn
from .config import log
from .tools import MCPExecutor, model_result, tool_definitions

FINAL_TOOL_PROMPT = """No further tool calls are available for this turn. Give the user the most useful response you can from the information already gathered.

If you can answer the request, do so. Otherwise, provide a continuation checkpoint: summarize what you established, preserve the key facts, sources, identifiers, and intermediate results needed to continue, and explain what remains unresolved and the next steps.

The next turn will retain this response but will not retain the tool calls, results, or native reasoning. Include enough concrete detail to continue without repeating completed work where possible. Clearly distinguish completed actions from planned actions and uncertain outcomes."""


def iter_tool_events(
    *,
    events,
    backend,
    model,
    messages,
    settings,
    servers,
    limits,
):
    """Stream model turns and execute requested tools with context scoped to this invocation.

    Parameters
    ----------
    events : callable
        Model event adapter, supplied by the conversation for patchable tests.
    backend, model : str
        Selected API and model.
    messages : list of dict
        Existing model-facing conversation.
    settings : dict
        Provider settings, without local settings.
    servers : list of dict
        Validated MCP servers.
    limits : dict
        Validated local tool limits.

    Yields
    ------
    ModelEvent
        Model events for answer, reasoning display, and usage reporting.
    """
    context = MCPExecutor(servers, limits["timeout"]) if servers else nullcontext(None)
    working = list(messages)
    call_count = 0
    total_usage = None
    force_final = False
    with context as executor:
        settings = settings.copy()
        if executor and executor.tools:
            definitions = tool_definitions(executor.tools, backend)
            existing = settings.get("tools", [])
            existing_names = {
                t.get("name", t.get("function", {}).get("name")) for t in existing
            }
            if existing_names & {t["name"] for t in executor.tools}:
                raise ValueError(
                    "MCP tool name collides with a configured provider tool"
                )
            settings["tools"] = existing + definitions
            if backend == "responses" and settings.get("reasoning"):
                settings["include"] = list(
                    dict.fromkeys(
                        settings.get("include", []) + ["reasoning.encrypted_content"]
                    )
                )
        # The execution budget permits N complete tool rounds, followed by
        # one additional model request that can only answer or leave a checkpoint.
        for round_index in range(limits["max_rounds"] + 1):
            final_request = (
                force_final
                or round_index == limits["max_rounds"]
                or call_count >= limits["max_calls"]
            )
            request_settings = settings
            if final_request:
                request_settings = {
                    key: value
                    for key, value in settings.items()
                    if key
                    not in {
                        "tools",
                        "tool_choice",
                        "max_tool_calls",
                        "parallel_tool_calls",
                    }
                }
                working.append({"role": "user", "content": FINAL_TOOL_PROMPT})
                log.warning(
                    "MCP tool budget reached; requesting an answer or continuation checkpoint without tools"
                )
            if (
                len(json.dumps([working, request_settings], ensure_ascii=True))
                > limits["max_context_chars"]
            ):
                raise ValueError(
                    "Conversation exceeded textllm.tools.max_context_chars"
                )
            text = []
            response = None
            completed = False
            round_usage = None
            for event in events(
                backend=backend,
                model=model,
                messages=working,
                settings=request_settings,
            ):
                if event.kind == "usage":
                    round_usage = _merge_usage(round_usage, event.data)
                    continue
                if event.kind == "completed":
                    response = event.data
                    completed = True
                elif event.kind == "output_text_delta":
                    text.append(event.text)
                # Preserve partial text/reasoning before surfacing stream failures.
                yield event
            if not completed and servers:
                raise ValueError("Model stream ended without a completed response")
            if round_usage:
                total_usage = _sum_usage(total_usage or {}, round_usage)
                yield ModelEvent("usage", data=total_usage)
            native, calls = native_turn(backend, response)
            if not calls:
                if (call_count or final_request) and not "".join(text).strip():
                    raise ValueError(
                        "Model completed without answer text after tool execution"
                    )
                return
            if executor is None:
                raise ValueError(
                    "Model requested a local tool but no MCP server is configured"
                )
            if final_request:
                raise ValueError(
                    "Model requested a local tool during the final tools-disabled response; requested calls were not executed"
                )
            exceeds_calls = call_count + len(calls) > limits["max_calls"]
            # Reject a batch as a whole rather than executing an arbitrary subset.
            arguments = (
                [] if exceeds_calls else [executor.validate(call) for call in calls]
            )
            working.append(
                {
                    "role": "assistant",
                    "content": "".join(text),
                    "_native": native,
                    "_backend": backend,
                }
            )
            if exceeds_calls:
                working.extend(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": "Tool call not executed: this batch exceeds the remaining textllm.tools.max_calls budget.",
                        "is_error": True,
                    }
                    for call in calls
                )
                force_final = True
                continue
            call_count += len(calls)
            for call, parsed in zip(calls, arguments):
                identity = executor.identity(call)
                target = ".".join(
                    part
                    for part in (
                        identity.get("server"),
                        identity.get("tool", call["name"]),
                    )
                    if part
                )
                log.info(
                    "MCP call started: %r (call %r, round %d)",
                    target,
                    call["id"],
                    round_index + 1,
                )
                started = monotonic()
                try:
                    result = executor.execute(call, parsed)
                except BaseException:
                    log.error(
                        "MCP call outcome unknown: %r (call %r, %.2fs); not retried automatically",
                        target,
                        call["id"],
                        monotonic() - started,
                    )
                    raise
                output, is_error = model_result(result, limits["max_result_chars"])
                if is_error:
                    status = (
                        "returned an error"
                        if result.get("isError")
                        else "returned unsupported or oversized output"
                    )
                    log.warning(
                        "MCP call %s: %r (call %r, %.2fs)",
                        status,
                        target,
                        call["id"],
                        monotonic() - started,
                    )
                else:
                    log.info(
                        "MCP call completed: %r (call %r, %.2fs)",
                        target,
                        call["id"],
                        monotonic() - started,
                    )
                working.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": output,
                        "is_error": is_error,
                    }
                )


def _sum_usage(first, second):
    result = first.copy()
    for key, value in second.items():
        if isinstance(value, dict):
            result[key] = _sum_usage(result.get(key, {}), value)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            result[key] = result.get(key, 0) + value
        else:
            result[key] = value
    return result
