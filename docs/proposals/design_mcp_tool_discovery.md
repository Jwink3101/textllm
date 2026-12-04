# Scalable MCP Tool Discovery

## Status

This is a proposed design for large MCP tool catalogs. It does not describe currently implemented behavior. Configuration names, thresholds, and model-facing discovery tool names are provisional until implementation.

The central design principle is:

> Discover the complete MCP catalog locally, but send the model only the definitions it currently needs, without making any configured tool unreachable.

## Summary

Textllm currently discovers every tool from every configured MCP server and adds every tool definition to every conversational model request. This is simple and works well for small catalogs, but large servers can consume substantial context, exceed provider tool limits, increase cost and latency, and make tool selection less reliable. The existing context-size guard rejects an oversized request; it does not reduce the catalog.

This proposal adds three exposure modes:

- `all` preserves the current behavior and sends every MCP tool definition.
- `search` sends only local discovery tools initially and loads selected MCP definitions on demand.
- `auto` uses direct exposure for small catalogs and search for catalogs exceeding a configurable count or serialized-size threshold.

Search is a textllm-local operation over the already discovered catalog. It does not require MCP server support, an embedding model, a vector database, or a new network service. The model searches compact metadata, loads a bounded set of full tool definitions, and then calls those tools through the existing typed, validated MCP execution path.

The full catalog remains available for discovery. Search is a context-management mechanism, not a security boundary or an approval policy.

## Current Behavior

The current request path has four relevant properties:

1. `MCPExecutor` follows every `tools/list` page and accumulates all returned tools. Pagination protects discovery; it does not limit how many definitions are retained.
2. Every schema is validated during connection setup, and every tool receives a stable provider-safe generated name.
3. `iter_tool_events()` appends the entire catalog to `settings["tools"]` before the first model request and keeps it there for every tool-loop round.
4. `max_context_chars` measures serialized conversation history plus provider settings, including all definitions. If the result exceeds the configured budget, the invocation fails before that model request.

`max_rounds` and `max_calls` do not help with definition overhead. They bound execution after definitions have already been sent. The timeout is per MCP operation and does not limit aggregate catalog size.

The important distinction is that MCP discovery is paginated, but model exposure is not lazy. Textllm has the complete catalog locally and can add a discovery layer without changing MCP servers. Search reduces model-facing definition overhead; it does not eliminate connection, pagination, schema-validation, or other startup costs.

## Goals

The design should:

- Keep the current direct-exposure behavior for small and existing explicitly configured setups.
- Make request tool-definition size approximately proportional to the number of loaded tools, not the total catalog size, when search mode is active.
- Preserve access to every configured tool through deterministic discovery.
- Work consistently with completion, Responses, and Messages backends.
- Reuse existing generated names, route lookup, JSON Schema validation, execution limits, native tool history, and recovery behavior.
- Keep MCP connection and credential handling unchanged.
- Keep automatic-title requests completely isolated from MCP and discovery tools.
- Bound search results, loaded definitions, discovery rounds, and model-facing metadata.
- Avoid new runtime dependencies and external search services.
- Make mode selection and threshold decisions observable without logging tool arguments, result bodies, credentials, or potentially sensitive search queries.

## Non-goals

The initial design does not attempt to:

- Add an MCP server-side search protocol.
- Require servers to support pagination, filtering, tags, or search.
- Add embeddings, semantic vector search, or a persistent search index.
- Automatically infer a minimal safe set of tools from the user's latest message.
- Provide per-tool authorization, approval, or command-trust controls.
- Make untrusted tool descriptions safe.
- Cache MCP connections or catalogs across invocations.
- Replay discovery operations as durable MCP tool exchanges.
- Add provider-specific tool-search features to the common configuration surface.
- Guarantee that a model will find or select the best tool.

A static per-server allowlist or denylist would complement this design and may be implemented separately. Search must not be presented as a substitute for such access controls.

## Proposed Configuration

Add a local `[textllm.tool_search]` table. It is reserved for textllm and must never be forwarded to any-llm.

```toml
[textllm.tool_search]
mode = "auto"
tool_threshold = 40
definition_char_threshold = 50000
max_results = 10
max_loaded_tools = 32
max_loaded_chars = 100000
```

The proposed keys are:

| Key | Type | Proposed default | Meaning |
| --- | --- | --- | --- |
| `mode` | String | `"auto"` | `"auto"`, `"all"`, or `"search"`. |
| `tool_threshold` | Positive integer | `40` | In `auto` mode, use search when the MCP catalog contains more than this many tools. |
| `definition_char_threshold` | Positive integer | `50000` | In `auto` mode, use search when serialized direct tool definitions exceed this many characters. |
| `max_results` | Positive integer | `10` | Maximum catalog entries returned by one search operation. A hard implementation ceiling should also apply. |
| `max_loaded_tools` | Positive integer | `32` | Maximum simultaneously loaded MCP tools in search mode. |
| `max_loaded_chars` | Positive integer | `100000` | Maximum serialized definitions for simultaneously loaded MCP tools. |

The thresholds are starting points to validate with deterministic request-size tests and representative catalogs, not claims about a particular provider's token window. Definition count and serialized size both matter: many tiny tools and one enormous schema are different problems.

`mode = "all"` always uses the existing direct path:

```toml
[textllm.tool_search]
mode = "all"
```

`mode = "search"` always uses discovery for MCP tools, even when only one tool exists. Provider-hosted `[llm].tools` remain directly configured and are not deferred.

`mode = "auto"` makes one decision per conversational invocation, after MCP discovery and before the first conversational model request. It must not switch modes between rounds. Existing provider-hosted tool definitions count toward the serialized direct-definition size because they share the same request budget, although search cannot reduce them.

If no MCP tools are discovered, no discovery tools are added and the mode has no effect. Invalid modes, booleans, nonpositive values, unknown keys, and values above implementation safety ceilings fail validation before conversation mutation. The new table follows normal settings merging and one-pass environment expansion. Automatic-title settings cannot enable discovery or cause an MCP connection.

## Catalog Architecture

Introduce a local catalog abstraction, conceptually owned by `textllm/tools.py`, while retaining `MCPExecutor` as the owner of live sessions and execution routes.

A catalog entry should contain:

- The stable generated model-facing name.
- The configured server name.
- The original MCP tool name.
- The description, retained as untrusted text.
- The validated input schema.
- The serialized direct-definition size for the selected backend.
- Search tokens or other derived, disposable search metadata.

The catalog remains in memory for the invocation. It is not a new registry that users must configure, and it does not alter MCP discovery. Search never invokes `tools/call`, opens another connection, or asks the MCP server to filter results.

The existing routes remain authoritative for execution. Loading a search result only makes its existing route eligible for model calls. It must not construct a route from model-provided server names, URLs, commands, or arbitrary MCP tool names.

All catalog tools remain subject to the current schema validation. Search must not defer validation in a way that lets malformed server definitions fail only after external side effects. If startup validation is later made lazy for performance, that requires a separate design with strict validation before any call.

## Model-facing Discovery Interface

Search mode initially adds two textllm-owned function tools, provisionally named:

- `textllm__search_tools`
- `textllm__load_tools`

These names must be checked against provider-hosted tools and generated MCP names. A collision fails clearly rather than replacing either definition. They are local orchestration tools, not MCP tools, and they never appear in title requests.

### Search Tool

The proposed search input is:

```json
{
  "type": "object",
  "properties": {
    "query": {
      "type": "string",
      "description": "Words describing the operation or information needed."
    },
    "server": {
      "type": "string",
      "description": "Optional configured server name to restrict the search."
    },
    "limit": {
      "type": "integer",
      "minimum": 1,
      "description": "Maximum results, bounded by textllm configuration."
    }
  },
  "required": ["query"],
  "additionalProperties": false
}
```

A result should be compact and bounded:

```json
{
  "results": [
    {
      "name": "github__get_issue_0123456789ab",
      "server": "github",
      "tool": "get_issue",
      "description": "Get an issue from a repository.",
      "parameters": ["owner", "repo", "issue_number"],
      "loaded": false
    }
  ],
  "total_matches": 1,
  "truncated": false,
  "next": "Use textllm__load_tools with exact result names before calling a tool."
}
```

Descriptions and total output must be length-bounded. The result includes top-level parameter names to help the model choose between candidates, but not complete schemas. `total_matches` and `truncated` make result limiting visible rather than silently presenting a subset as the whole catalog.

An empty result is a successful search, not an MCP failure. It should include useful non-sensitive catalog guidance, such as configured server names and tool counts, so the model can broaden or redirect the query.

### Load Tool

The proposed load input is:

```json
{
  "type": "object",
  "properties": {
    "names": {
      "type": "array",
      "items": {"type": "string"},
      "minItems": 1,
      "description": "Exact generated names returned by textllm__search_tools."
    },
    "replace": {
      "type": "boolean",
      "description": "Replace the current loaded set instead of adding to it.",
      "default": false
    }
  },
  "required": ["names"],
  "additionalProperties": false
}
```

A successful load returns a short acknowledgement, the loaded names, and current budget usage. The next model request contains the actual full definitions through the existing backend-specific adapter. Search results should not duplicate complete schemas into tool-result text and then send the same schemas again as definitions.

Loading is additive by default. `replace = true` changes only the definitions offered in subsequent requests of the active invocation.

The active set is kept in stable sorted order for deterministic requests. Duplicate names are harmless and deduplicated. Unknown names, malformed names, excessive batch sizes, and budget violations leave the active set unchanged and return a recoverable local error result whenever possible.

## Search Behavior

Start with deterministic lexical search implemented using the standard library. Semantic retrieval can be evaluated later, but is not necessary to establish the architecture.

The search index should include:

- Original and generated tool names, with underscore, hyphen, punctuation, and case normalization.
- Configured server names.
- Tool descriptions.
- Input-schema property names and, within strict bounds, property descriptions.

Ranking should prefer exact and token matches in names over server matches, and server matches over description or schema matches. A reasonable implementation can use weighted token matching rather than a complex information-retrieval dependency. Ties must be resolved deterministically, ultimately by generated name.

The index must not execute regular expressions supplied by the model. Queries are data, not code or glob patterns. Very long queries and result fields are truncated or rejected according to explicit limits.

The model can issue multiple searches with different terms. Search mode therefore does not impose a one-shot top-k decision based only on the user's wording. This is important because the right tool may use domain-specific vocabulary absent from the user's request.

Search quality should be evaluated with realistic name/description catalogs. If lexical retrieval proves inadequate, an optional semantic ranker could be considered later without changing the load/execute protocol. It must not introduce a required hosted dependency or make default tests nondeterministic.

## Tool-loop Flow

The intended search-mode sequence is:

```text
Model request: discovery tools + provider-hosted tools
    |
    v
textllm__search_tools("repository issues")
    |
    v
Compact local result; no MCP call
    |
    v
textllm__load_tools(names=[...])
    |
    v
Active set updated; no MCP call
    |
    v
Model request: discovery tools + loaded MCP definitions + provider-hosted tools
    |
    v
Model calls a loaded MCP tool
    |
    v
Existing route validation -> existing MCP execution -> in-memory call/result context
    |
    v
Model request with tool result -> final answer
```

Discovery calls are part of the invocation's working context, so subsequent model requests include the model's own discovery calls and their local results. They are local orchestration operations.

The following rules keep execution bounded and deterministic:

- Discovery operations consume model rounds and must remain within `max_rounds`.
- Add a separate bounded discovery-operation count if needed; `max_calls` retains its current meaning as the maximum number of actual MCP calls. Search calls must not silently consume the user's MCP execution-call budget.
- Actual MCP calls still count against `max_calls` and all existing output, timeout, context, and recovery limits.
- A tool must be active before a model response can call it. Loading and calling a newly loaded tool in the same parallel response is rejected because the model could not yet have received its definition.
- Validate every call in a model response before executing any external side effect, as the current loop does for MCP argument validation. A batch containing an unloaded or unknown tool must not partially execute.
- Route actual calls through `MCPExecutor.validate()`, `identity()`, and `execute()` exactly as direct mode does.
- Preserve current behavior when the model produces a final answer without using tools. Search mode does not require a tool call.
- Preserve current incomplete-stream, empty-final-answer, interruption, and unknown-outcome handling.

Local discovery failures should be distinguishable in logs and tests from MCP transport failures. An unsuccessful search or load does not imply that an external action may have occurred, so the unknown-outcome MCP recovery path must not be used for it.

## Request Budgets

The existing `max_context_chars` check remains the final guard before every model request. It must measure the actual serialized working history and effective provider settings, including discovery tools, loaded definitions, provider-hosted tools, and prior discovery results.

Search mode changes what is offered; it does not bypass the context guard. Repeated searches can still grow working history, and a long ordinary conversation can still exceed the budget. Those cases should fail explicitly rather than silently dropping history or search operations.

`max_loaded_tools` and `max_loaded_chars` prevent the model from gradually recreating the original oversized catalog. A load that would exceed either limit returns an error and leaves the previous active set intact. `replace = true` provides a way to continue with a different bounded set.

A single tool whose schema exceeds `max_loaded_chars` requires an explicit configuration change. The error should report the tool name and relevant sizes without dumping the schema into logs. It may still be usable in `mode = "all"` if the overall context and provider accept it.

Automatic mode should use the same JSON serialization conventions as the request-size guard. It should calculate the prospective direct tool payload after backend adaptation so Responses, completion, and Messages differences do not produce surprising threshold decisions.

## Invocation Context

Discovery calls and actual MCP exchanges remain in memory for the current invocation. Preserve native reasoning and call/result ordering throughout that loop. The next user turn starts from the saved Markdown conversation, with tools discovered afresh from current configuration.

## Provider Tool Settings and Backend Behavior

Provider-hosted tools remain under `[llm].tools` and are not deferred by MCP search. Existing completion, Responses, and Messages adaptation continues to apply to the combined effective tool list.

The implementation must preserve the following:

- Automatic-title requests remove `tools`, `tool_choice`, and `max_tool_calls`, never connect MCP, and never expose discovery tools.
- Existing Responses encrypted-reasoning inclusion for MCP continuation is retained when appropriate.
- Discovery and loaded MCP definitions use the same backend-specific `tool_definitions()` conversion as direct mode.
- Stable ordering is maintained wherever definitions are added.
- Existing provider settings remain unchanged in saved TOML and are not mutated while constructing per-round tool lists.

`tool_choice` needs explicit treatment. A value such as `"auto"`, `"required"`, or `"none"` can retain its provider meaning, although `"none"` naturally prevents discovery calls. A provider-specific choice naming one MCP function cannot work if that function is deferred. Textllm must not silently rewrite the user's setting. It should either expose that named MCP tool directly as a documented exception or reject the incompatible configuration with an actionable error. Provider-hosted named tools remain unaffected.

Provider-native deferred-loading or tool-search capabilities may become useful optimizations later. They should be optional backend-specific implementations behind the same local catalog semantics, not a requirement for the portable design.

## Configuration and Lifecycle Validation

Validate `[textllm.tool_search]` with the other local settings before appending prompts, creating a conversation, or invoking a model. Invalid values must not mutate existing files.

The table is local configuration and participates in existing recursive settings merging and one-pass `${NAME}` expansion. Environment-substituted numeric strings do not change type, consistent with the rest of configuration handling.

Mode selection happens only after successful MCP discovery. Connection, pagination, duplicate-name, and schema failures retain current behavior. Search does not suppress those failures or turn a partially discovered catalog into an apparently complete one.

Template creation may preserve unresolved runtime references as it does today. Merely creating a conversation from a template must not connect MCP or build a search index.

## Security and Trust

Search does not reduce the privileges of configured MCP servers or tools. A model that could previously call a dangerous tool can now search for it instead. Conversely, failing to find a tool is not a security control.

Additional requirements:

- Treat names, descriptions, schemas, and search results as untrusted server-provided data.
- Bound search-result text so a malicious or enormous description cannot recreate the original context problem.
- Never log credentials, tool arguments, result bodies, raw schemas, or search-result payloads as part of routine discovery logging.
- Avoid logging raw search queries by default because they can contain user data.
- Resolve loads only against exact generated names in the local catalog. Do not accept URLs, commands, executable names, or arbitrary server/tool pairs.
- Keep schema validation and route validation between loading and execution.
- Preserve the existing warning that MCP servers and outputs are untrusted and no execution-approval flow is implied.

Static server/tool selection and approval policies remain separate design work. If a user needs a hard guarantee that a tool cannot be called, that guarantee must be enforced outside search.

## Diagnostics

At DEBUG verbosity, report:

- Selected exposure mode and whether it was explicit or automatic.
- Total discovered MCP tool count and serialized direct-definition size.
- Configured thresholds and the reason search was selected.
- Per-search match counts, result counts, truncation, and elapsed local search time.
- Load counts, active-set counts, active serialized size, and budget rejections.
- Discovery-operation counts alongside existing MCP round/call information.

These records should omit raw queries, result bodies, full schemas, credentials, URLs, command arguments, and tool-description text. Tool names may be included only where existing diagnostics already consider them appropriate. Search and load are local operations and must not produce misleading `MCP call started` or `MCP call outcome unknown` records.

The ordinary INFO call log remains focused on actual MCP execution. A user should not see an external-tool warning merely because local discovery failed.

## Testing Strategy

All default tests must remain deterministic and isolated, using synthetic catalogs and the existing fake model path. No live provider or personal MCP server is required.

### Configuration and mode selection

Cover:

- Every mode, invalid values, unknown keys, booleans, zero and negative values, and implementation ceilings.
- Recursive overrides and one-pass environment expansion.
- Count and serialized-size threshold boundaries, including provider-hosted tools in the size calculation.
- Empty catalogs and `mode = "search"` with no MCP configuration.
- Stable mode selection across all rounds of one invocation.
- Invalid configuration before conversation creation or prompt mutation.
- Template-only creation without MCP connections or runtime variables.
- Title isolation with MCP and discovery configured.

### Search and loading

Cover:

- Case, punctuation, underscores, original names, generated names, server names, descriptions, and schema property names.
- Deterministic ranking and tie-breaking.
- Server filters, result limits, total-match reporting, truncation, empty results, and oversized descriptions.
- Query length limits and non-execution of query text.
- Exact-name loading, duplicate names, unknown names, additive loads, replacement loads, and stable active ordering.
- Count and character budget failures leaving the previous active set unchanged.
- A single oversized tool and recovery through `replace` or explicit configuration.
- Collisions between reserved discovery names and provider or MCP definitions.
- No credential, query, schema, or description leakage in logs.

### Orchestration and backends

Across completion, Responses, and Messages, cover:

- Search, load, actual MCP call, tool result, and final answer.
- Multiple searches and loads, replacement, and direct final answers without tools.
- Calls to unloaded tools failing before any call in the batch executes.
- Loading and calling a newly loaded tool in the same response being rejected.
- Actual MCP schema validation, execution limits, native reasoning, streamed output, and recovery remaining unchanged.
- Discovery rounds versus `max_calls` accounting.
- Context-budget failures after repeated searches without silent history truncation.
- Provider-hosted tools coexisting with discovery and loaded MCP tools.
- Compatible `tool_choice` handling and explicit failure or direct exposure for a deferred named tool.
- Stdout, Markdown streaming, provisional tails, interruption, and trailing User-block behavior remaining correct throughout discovery calls.

### Large catalogs

Cover bounded request sizes, discovery pagination and failures, and isolated fresh-process tests without live providers or personal servers.

## Implementation Outline

A conservative implementation can be divided into independently testable stages.

### Stage 1: Catalog accounting

- Add the in-memory catalog representation and serialized-size calculations while preserving direct exposure exactly.
- Refactor `MCPExecutor` only as needed to expose catalog metadata without losing live routes.

This stage should not change model-visible behavior in direct mode.

### Stage 2: Explicit search mode

- Add `[textllm.tool_search]` validation with `mode = "all"` as the compatibility default during development.
- Implement local search, discovery tool schemas, active-set management, and per-round effective tool lists.
- Add local discovery events to the orchestration loop using invocation-scoped context.
- Enforce discovery and loaded-definition budgets.
- Test all three backends and invocation-context/interruption invariants.

At this stage users opt in with `mode = "search"`.

### Stage 3: Automatic mode

- Implement the count and serialized-size thresholds.
- Validate threshold choices against synthetic and representative catalogs.
- Make `auto` the default only after explicit search mode is stable, while retaining `mode = "all"` as an escape hatch.
- Document expected behavior and update current configuration, MCP, testing, and format documentation only when the feature is implemented.

### Stage 4: Optional refinements

Evaluate separately:

- Static per-server allowlists or denylists.
- Better lexical ranking or schema summarization.
- Provider-native deferred tool loading where supported.
- A user-facing catalog inspection command.
- Persistent catalog caching with explicit invalidation and credential-safe storage.

These refinements should not block the basic large-catalog solution.

## Alternatives Considered

### Raise `max_context_chars`

This only moves the failure to a larger local threshold or to the provider. It does not reduce token cost, latency, tool-selection confusion, provider tool-count limits.

### Send only the top matches for the user's latest message

A one-shot prefilter is simpler but has poor recall. The user's wording may not match tool vocabulary, and later tool results may reveal a need for a different tool. Model-driven iterative search is more flexible. A transparent prefilter could be an optional optimization later, but silently hiding tools is not an acceptable default.

### Expose only a generic `call_tool(name, arguments)` function

This minimizes definitions, but it discards most of the typed provider tool-call interface and makes arguments a nested generic payload. It also complicates backend-native history and validation. Search followed by loading real definitions preserves the existing typed path. A generic execution API could remain a separately designed compatibility fallback.

### Return complete schemas in search results

This avoids a second load operation but can make one search nearly as large as direct exposure. Compact search followed by bounded schema loading gives better control over context.

### Use embeddings or a vector database

Semantic retrieval may improve some queries, but it adds dependencies, model/provider choices, cost, persistence questions, and nondeterministic tests. Deterministic lexical search is sufficient to validate the architecture and may remain preferable for a local CLI.

### Rely exclusively on provider-native tool search

Provider features differ and do not cover all supported backends or local MCP execution. Textllm still needs a portable local catalog and execution policy. Native support can be an optimization behind the same semantics.

## Open Questions

Before implementation, maintainers should decide:

- Whether the final local table should be named `tool_search`, `tool_discovery`, or folded into `[textllm.tools]` with a revised validator.
- The initial auto-mode thresholds after measuring real definition payloads.
- Whether loading should return only an acknowledgement or also a compact schema summary for model planning.
- The exact `tool_choice` exception behavior for a named but deferred MCP tool.
- Whether discovery operations need a separate configurable limit in addition to `max_rounds`.
- How much schema property text should be indexed without making search results noisy or vulnerable to oversized descriptions.
- Whether static allowlists should be implemented first as an independent safety and context-management feature.

These choices do not change the core recommendation: retain complete local discovery, but make model-facing MCP definitions bounded and demand-driven for large catalogs.

## Expected Outcome

For a catalog of thousands of tools, search mode should keep the initial model request close to the size of the discovery interface plus provider-hosted tools. Subsequent requests grow only by explicitly loaded definitions and bounded discovery history. The model can still reach any configured tool, actual execution retains existing validation and recovery guarantees.

Direct mode remains available for users who prefer a fixed, fully visible tool list and for providers or workflows where search round trips are undesirable. The result is a scalable option without changing textllm's Markdown-first conversation model.

## Generation

This proposal was created with the pi coding agent using the `amazon/ergo-1.0` model via OpenRouter.
