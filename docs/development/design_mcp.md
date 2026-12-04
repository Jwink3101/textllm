# MCP Support

> [!NOTE]
> This document defines essential capabilities, desired outcomes, and necessary constraints. Unspecified behavior is intentionally flexible. Prefer simple, idiomatic, maintainable implementations over exact behavioral conformity where that behavior is incidental. Do not introduce disproportionate complexity to satisfy minor preferences.

## Status and Scope

Implemented initial scope; see [user documentation](../mcp.md). This document preserves the lightweight design intent. Add MCP tools while preserving textllm's Markdown workflow and leaving the executor boundary open to other tool integrations later.

Initial scope: stdio servers and Streamable HTTP servers with no authentication or a configured bearer token. Support text and structured JSON results. OAuth flows, other media, MCP prompts/resources as standalone features, sampling, and elicitation are deferred. Execution approval policy is also deferred; this implementation adds no command-trust approval flow.

## Configuration

List servers directly in the conversation's local settings. Discover and expose all tools from each listed server; no separate registry or selection table is required.

```toml
[[textllm.mcp]]
url = "https://example.com/mcp"
bearer_token = "${SEARCH_MCP_TOKEN}" # Optional; literal tokens also work

[[textllm.mcp]]
command = ["my-search-server", "--index", "/some/path with spaces"]
```

- Require exactly one of `url` or `command`. Infer Streamable HTTP or stdio respectively.
- Accept `command` as an argument array or a command-line string. Arrays preserve arguments exactly; strings use documented shell-style argument splitting, without shell execution, pipelines, or command substitution.
- An optional `name` identifies a server. Otherwise generate an identifier, disambiguate colliding tool names, and retain the mapping during execution.
- Optional `env` values supply environment variables to a stdio server.
- Keep all MCP settings local; do not forward them as provider settings. Existing `[llm].tools` continues to configure provider-hosted tools.
- Preserve existing override semantics: overriding `textllm.mcp` replaces the array.

After environment loading and settings merging, expand `${NAME}` once in every parsed TOML string value, including nested provider and local settings. Use one snapshot of the loaded environment. Keys, comments, non-string values, and conversation text are unchanged. Template-only creation preserves unresolved variables; resolve and validate them when executing the conversation. `$${NAME}` produces literal `${NAME}`. Missing variables fail before server launch or conversation mutation. Parse TOML before expansion, and do not expand substituted values recursively. For a command string, split arguments before expansion so substituted paths containing spaces remain one argument.

`bearer_token` is the HTTP bearer-token value, supplied literally or with `${NAME}` through the ordinary one-pass settings expansion. Require a non-empty string; do not perform a second environment lookup. Redact the field from settings logs. A literal token remains in the saved conversation settings.

## In-Memory Context and Reasoning

Tool calls, results, and provider-native reasoning stay in memory for the active model/tool loop. After control returns to the user, later requests use the Markdown user/assistant conversation only. Tool payloads and native reasoning are not saved or sent on later user turns. Reasoning display remains local-only and does not control the in-memory continuation context.

Preserve complete native response structures, call/result pairing, signatures, encrypted reasoning, and ordering throughout the active loop. Do not reconstruct native state from editable Reasoning blocks. Automatic-title requests exclude tools and reasoning.

## Execution and Recovery

Model adapters expose tool calls and consume native tool results. A generic orchestration loop invokes an executor; MCP is the first executor and handles server connection, discovery, and calls. Continue streaming assistant text to stdout and Markdown.

Log each execution start and outcome with server/tool identity, call ID, round, and elapsed time, using normal CLI verbosity. Exclude arguments, result bodies, credentials, and raw transport exceptions. Console records interrupting streamed stdout start on a separate line without altering the Markdown answer.

Preserve call/result pairing and message ordering, including multiple calls in one response. Start with sequential execution. Include available tool definitions in requests offering tools, in a stable order. Preserve current-loop context faithfully; do not automatically summarize it or send transport logs and credentials. Avoid duplicate copies of the same structured result in model context.

Validate complete arguments before calling a tool. Set finite call/round, timeout, output, and context limits. Report tool errors as results where appropriate; explicitly report unsupported output content rather than silently dropping it. Do not automatically fetch resource links.

Keep partial assistant text on interruption. An interrupted call can have an unknown outcome; stop without automatically retrying it or implying that external effects were rolled back. Execution state lasts only for this invocation.

## Security and Required Documentation

This is a local CLI: configured stdio commands run with the invoking user's privileges and access. MCP output is untrusted data. A future hosted service must revisit command execution and credential isolation and would likely disable stdio. Execution approval policy remains deferred.

Implementation must document configuration and interpolation, tool exposure, invocation-scoped context, reasoning display, supported outputs, limits, interruption behavior, and the local/hosted security distinction. Keep current user and development documentation aligned with the implemented behavior.

## Budget Finalization

The defaults permit 20 complete model/tool rounds and 100 executed calls. An N-round execution budget allows one additional model request after those N full rounds; `max_rounds = 10` therefore permits an eleventh model request. At a round or call limit, keep current native context in memory and remove tools and forced selection settings for this last request. Reject batches exceeding the remaining call budget as a whole, with paired error results for all unexecuted calls. Request a useful answer or continuation checkpoint with the [documented instruction](../mcp.md#final-request-at-the-tool-budget); save the response, not the instruction. Context limits and failures still apply, and the final request cannot execute tools or recurse into another checkpoint attempt.
