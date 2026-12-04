# MCP Tools

textllm uses the MCP Python SDK v2 (`mcp>=2.3.0,<3`) to discover and call tools exposed by MCP servers. Configure servers in the conversation's TOML; all tools from those servers become available to the model. Supports stdio and Streamable HTTP, with no authentication or a configured HTTP bearer token. OAuth login and refresh are not supported.

See the [MCP template examples](../examples/README.md#mcp-examples) for placeholder HTTP, bearer-authenticated HTTP, local stdio, and mixed MCP/web-search starting points.

## Configuration

```toml
[llm]
model = "openai/gpt-6-luna"

[[textllm.mcp]]
url = "https://example.com/mcp"
bearer_token = "${SEARCH_MCP_TOKEN}" # Optional; expanded at execution

[[textllm.mcp]]
command = ["my-search-server", "--index", "/some/path with spaces"]
name = "local_search" # Optional

[textllm.mcp.env]
SEARCH_API_KEY = "${LOCAL_SEARCH_KEY}"
```

Each entry requires exactly one of `url` or `command`. A URL selects Streamable HTTP. A command launches a stdio server and must speak MCP; an arbitrary command-line tool is not an MCP server.

A command can also be a string, such as `command = "my-search-server --index '/some/path with spaces'"`. Strings use POSIX shell-style argument splitting, without invoking a shell. Arrays supply exact arguments and are preferable for unusual filenames. Pipelines, shell substitutions, and shell home expansion do not run. Stdio processes inherit the invoking environment plus explicit `env` entries; HTTP entries do not accept `env`.

Names are optional, unique within the conversation, and contain 1-32 letters, digits, underscores, or hyphens. Defaults are `server_1`, `server_2`, etc. Model-facing tool names include a server prefix and stable tool-name hash to disambiguate tools and fit API naming limits. A supplied name keeps that prefix stable when entries are reordered.

MCP settings are local and never forwarded as provider parameters. Existing `[llm].tools` declarations still configure provider-hosted tools and can coexist with MCP. Overriding `textllm.mcp` replaces the entire array under the usual settings merge rules. Servers are connected afresh on each conversational invocation; automatic-title calls do not connect to them.

## Environment Expansion

MCP configuration uses the same [environment references as all TOML settings](../readme.md#environment-references-in-toml). There is no additional MCP expansion pass. Command strings are split before expansion, preserving spaces inside substituted arguments; arrays supply exact arguments.

`bearer_token` supplies the HTTP token itself: use `bearer_token = "${SEARCH_MCP_TOKEN}"` for environment-backed credentials, or `bearer_token = "your-token"` for a literal value. It must resolve to a non-empty string and is only supported for HTTP servers. It follows the same single expansion pass as other TOML strings, with no extra environment lookup, and becomes the `Authorization: Bearer ...` header. Token fields are redacted from settings logs, and resolved connection credentials are not written to tool history. A literal token remains in the Markdown settings, so use environment references when sharing or versioning conversations. Treat URLs and command arguments as configuration, not as places to embed credentials.

## Conversation Context

Tool calls, results, and provider-native reasoning stay in memory for the active model/tool loop. After control returns to the user, later requests use the Markdown user/assistant conversation only. Tool payloads and native reasoning are not saved or sent on later user turns. Reasoning display remains local-only and does not control the in-memory continuation context.

If a later question needs details present only in a tool result, the model must fetch them again. Tool definitions are discovered from the current MCP configuration on each invocation.

## Reasoning

The `reasoning_summary` modes are `omit` (default), `stderr`, and `block`. They control readable display. `block` streams returned text into local-only `Reasoning` blocks, `stderr` writes it directly to standard error after completion, and `omit` displays none. Standard output contains assistant answers only.

Within the active tool loop, native reasoning items, signatures, and encrypted content are passed back unchanged with tool calls and results. Displayed Reasoning blocks never supply native continuation state. For Responses MCP requests with configured reasoning, textllm requests encrypted reasoning content for this in-memory continuation. Automatic-title requests exclude tools and reasoning.

## Results and Limits

Initial support covers text and structured JSON results. When structured JSON is present, send it once rather than also sending its duplicate text serialization. Unsupported media/resource content or oversized output produces an explicit error result for the model; textllm does not automatically fetch resource links. MCP execution errors are also returned to the model. Transport interruption is different: an external action may have succeeded, so textllm stops with an unknown outcome and does not retry it automatically.

Calls execute sequentially after complete arguments pass the discovered JSON Schema. Tool definitions are sent in stable order. History is not automatically summarized or truncated. Optional positive execution limits are:

```toml
[textllm.tools]
max_rounds = 20
max_calls = 100
timeout = 60
max_result_chars = 100000
max_context_chars = 1000000
```

`max_rounds` bounds tool-execution rounds before a final model response; `max_calls` bounds total calls in an invocation. `timeout` is the per-MCP-operation timeout in seconds. `max_result_chars` bounds the model-facing result. `max_context_chars` bounds serialized history and provider settings, including tool definitions, before each model request. This is a character budget, not a provider token-window estimator. Provider output/token limits still belong under `[llm]`. Usage reports aggregate the conversational model calls in the tool loop and exclude automatic titles.

### Final Request at the Tool Budget

`max_rounds` counts complete model/tool rounds: a model requests tools, the calls execute, and their results join the next request. With `max_rounds = 10`, ten such rounds are allowed, followed by an eleventh model request with tools disabled. The defaults allow twenty complete rounds plus a twenty-first request. A response that finishes earlier does not trigger an extra request.

Reaching `max_calls` triggers this final request early. If a requested batch would exceed the remaining call allowance, none of that batch executes; every requested call receives an error result explaining that it was not executed, and the next request is the final one. No arbitrary subset of the batch runs.

The final request retains all native calls, results, and reasoning from the active loop. It removes tool declarations and tool-choice/parallel-call settings for both MCP and provider-hosted tools, and appends this instruction only to the in-memory request:

> No further tool calls are available for this turn. Give the user the most useful response you can from the information already gathered.
>
> If you can answer the request, do so. Otherwise, provide a continuation checkpoint: summarize what you established, preserve the key facts, sources, identifiers, and intermediate results needed to continue, and explain what remains unresolved and the next steps.
>
> The next turn will retain this response but will not retain the tool calls, results, or native reasoning. Include enough concrete detail to continue without repeating completed work where possible. Clearly distinguish completed actions from planned actions and uncertain outcomes.

The answer or checkpoint streams and is saved as ordinary assistant text for the next user turn. The instruction itself is not saved. Token usage includes the final request. A warning identifies the budget-triggered transition; this does not retry any tool operation.

The final request still obeys `max_context_chars` and provider limits, and can fail or be interrupted. Empty output or an attempted local tool call on that request remains an error; textllm does not execute it or make another request. Context-limit, validation, provider, and uncertain transport failures stop normally rather than initiating this budget-specific checkpoint request.

## Call Logging

At the default verbosity, each MCP execution logs its start and completion to stderr. Records identify the original server/tool, the model's call ID, and the round at start; completion records include elapsed seconds. Tool error results and unsupported/oversized outputs produce warnings. An interrupted call logs an error with an unknown outcome and is not automatically retried. The CLI adds timestamps to these records.

With `-v`, DEBUG records also show connection/session initialization (including SDK-managed protocol negotiation), each `tools/list` page, and discovery totals. Setup operations log starts, completions or failures, server names, and elapsed seconds; discovery records include tool and page counts. URLs, command arguments, pagination cursors, credentials, and raw protocol payloads are excluded.

```text
INFO: MCP call started: 'deepwiki.ask_wiki_question' (call 'call_123', round 1)
INFO: MCP call completed: 'deepwiki.ask_wiki_question' (call 'call_123', 1.25s)
```

Arguments, result bodies, bearer tokens, and raw transport exception details are excluded from normal call logs, including at `-v`. Logs start on their own line if they interrupt streamed answer text, without inserting logging content into the Markdown response. Existing `-q`/`-v` verbosity controls apply; `-q` suppresses successful-call progress while retaining warnings and errors. Automatic-title requests do not execute tools.

Use `-vv` when troubleshooting to include underlying MCP exception tracebacks (including nested SDK errors) and forward stdio servers' stderr live. Server verbosity is separate: add flags such as `-vv` to the server's configured `command` to enable its own diagnostics. Server stderr and raw exception messages may contain sensitive details; they are shown only at this additional verbosity and never become model input, Markdown conversation content. Quiet flags offset verbosity, so `-vv -q` keeps the usual `-v` behavior.

## File Operations and Recovery

A conversation is a Markdown file; copying or moving it preserves its saved conversation. The public Python helpers `textllm.copy_conversation(source, destination)` and `textllm.move_conversation(source, destination)` reject existing destinations. Related images/includes/attachments still need separate handling. Do not run multiple writers against the same conversation.

Failures and interruptions preserve streamed assistant text and any displayed reasoning. Once a block is written, every streamed flush leaves a trailing empty User block, including while provider/MCP cleanup is pending. If no block is written, the file stays unchanged.

An empty or reasoning-only final response after tools is an error; an intermediate preamble is not the final answer. Answers present only in a completed provider payload are recovered without duplicating streamed text. Interrupted external operations may have succeeded: inspect the external system before requesting another attempt. Textllm never retries uncertain calls automatically. Tool execution state is not recoverable after the invocation ends.

## Security and Scope

This is a local CLI. Configured stdio commands run with the invoking user's privileges and environment. MCP outputs and tool descriptions are untrusted data. No additional command-trust or execution-approval flow is introduced. Configure servers appropriate for the permissions you intend to expose to the model.

A future hosted solution must revisit command execution, credentials, and user isolation and would likely disable stdio. OAuth, standalone resource/prompt workflows, server-requested model sampling/elicitation, other result media, and other tool executors remain outside this initial implementation.
