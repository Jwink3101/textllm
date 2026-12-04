# Configuration Reference

This reference covers all textllm configuration settings, environment variables, template placeholders, and CLI options. Provider settings are an open-ended pass-through to any-llm; the backend section lists common options rather than every provider parameter.

## Settings Format

Place settings in a fenced `toml` block in the Markdown conversation. Provider parameters belong under `[llm]`; local application settings belong under `[textllm]` and are never forwarded to the provider.

```toml
[llm]
model = "openai/gpt-5.5"
max_output_tokens = 4000
reasoning = { effort = "medium", summary = "auto" }

[textllm]
backend = "responses"
header_level = 2
tokens = "note"
reasoning_summary = "block"

[textllm.title]
reasoning = { effort = "low" }
```

TOML assignments belong to the most recent table header. For example, `temperature` after `[textllm]` is a local key and will not configure the model. Use `[llm.reasoning]` for a nested provider table and `[[llm.tools]]` for provider tool entries.

Legacy root-level provider parameters remain supported with one deprecation warning per invocation. Within one source, `[llm]` recursively overrides legacy settings. See the [settings migration guide](migration_llm_settings.md).

## Precedence and Overrides

Settings are resolved in this order:

1. Parse and normalize the saved conversation settings.
2. Apply each `-o` / `--override` TOML fragment in command-line order. Tables merge recursively; arrays, scalars, and other values replace earlier values. Each fragment is normalized separately, so later fragments win even when mixing legacy and `[llm]` syntax.
3. Expand environment references in the effective configuration once.
4. Apply dedicated flags where available: `--tokens` and `--header-level` override their corresponding local settings.

An omitted `llm.model` falls back to `TEXTLLM_DEFAULT_MODEL`. An omitted temperature stays absent from chat and title requests, regardless of `TEXTLLM_DEFAULT_TEMPERATURE`. Other provider defaults come from any-llm or the provider. Overrides do not rewrite saved TOML.

```bash
textllm -c -o 'llm.temperature = 0.3'
textllm -c -o 'llm.reasoning.effort = "high"' -o 'textllm.tokens = "stderr"'
textllm -c -o 'textllm.title.model = "openai/gpt-5.5"'
```

## Local Settings: `[textllm]`

| Key | Values/type | Default | Behavior |
| --- | --- | --- | --- |
| `backend` | `"completion"`, `"responses"`, `"messages"` | `"completion"` | Selects the any-llm API for chat and automatic titles. Model/provider support is required; textllm does not infer this from the model name. |
| `header_level` | Integer `0` through `6` | `TEXTLLM_DEFAULT_HEADER_LEVEL`, otherwise `0` | Heading level for newly written role markers. `0` writes plain separators. Existing markers remain unchanged. `--header-level` takes precedence. |
| `tokens` | `"none"`, `"stderr"`, `"note"` | `"none"` | Reports provider-returned usage for the successful conversational invocation, aggregated across tool-loop calls, excluding titles. `note` writes a local-only Note block. `--tokens` takes precedence. |
| `reasoning_summary` | `"omit"`, `"block"`, `"stderr"` | `"omit"` | Controls display of returned reasoning text. `block` writes local-only Reasoning blocks; `stderr` prints after completion even with quiet logging. Does not request reasoning from the provider. |
| `title` | Table | Empty | Provider overrides used only for automatic titles; see below. |
| `mcp` | Array of server tables | Empty array | Client-executed MCP servers; see below. |
| `tools` | Table of positive execution limits | Built-in limits below | Bounds local tool orchestration. This is separate from provider-hosted `llm.tools`. |

Note and Reasoning blocks are excluded from later model requests and titles. Tool calls, results, and provider-native reasoning stay in memory for the active model/tool loop. After control returns to the user, later requests use the Markdown user/assistant conversation only. Tool payloads and native reasoning are not saved or sent on later user turns. Reasoning display remains local-only and does not control the in-memory continuation context. See [reasoning and tools](reasoning_and_tools.md) and [MCP context](mcp.md#conversation-context).

### Automatic Titles: `[textllm.title]`

This table accepts provider settings directly, without a nested `[llm]`. It recursively merges over the chat provider settings for title generation. For example, overriding `reasoning.effort` retains an inherited `reasoning.summary`; arrays and scalar values replace earlier values. A title-specific `model`, `api_base`, or `api_key` may select a separate model/endpoint, but it must support the conversation's backend and inherited parameters.

Titles keep `[textllm].backend`; this table cannot select a different backend. Both inherited and title-specific `tools`, `tool_choice`, and `max_tool_calls` are removed. Title calls never connect MCP servers or report token usage. They summarize user/assistant history using a dedicated title system prompt instead of the original system/developer instructions, local notes, reasoning, or tool history. Messages also accepts a provider `system` setting; omit it from chat settings if it should not be inherited by titles.

The CLI defaults to `--title auto`: generation occurs only when the first line contains `!!AUTO TITLE!!`. `--title only` updates that marker without continuing chat; `--title off` skips title generation and renaming. There is no local TOML switch for these CLI modes.

### MCP Servers: `[[textllm.mcp]]`

All discovered tools from configured servers become available to the conversational model. Each entry requires exactly one of `url` or `command`.

| Key | Values/type | Default and restrictions |
| --- | --- | --- |
| `name` | String | `server_1`, `server_2`, etc. Must be unique and contain 1-32 ASCII letters, digits, underscores, or hyphens. |
| `url` | HTTP(S) URL string | Selects Streamable HTTP. Requires a hostname and no embedded username/password. Mutually exclusive with `command`. |
| `bearer_token` | Nonempty string | Optional HTTP bearer token, commonly `"${MCP_TOKEN}"`. HTTP only. No OAuth login/refresh support. |
| `command` | Nonempty string or array of strings | Selects a stdio MCP server. Strings use POSIX argument splitting before environment expansion; arrays preserve exact arguments. No shell is invoked. The executable must be nonempty. |
| `env` | Table of string values | Optional stdio environment additions/overrides. Inherits the process environment. Variable names must be nonempty and contain no `=`. Stdio only. |

```toml
[[textllm.mcp]]
name = "remote"
url = "https://example.com/mcp"
bearer_token = "${MCP_TOKEN}"

[[textllm.mcp]]
name = "local"
command = ["my-mcp-server", "--index", "path with spaces"]
env = { SERVICE_KEY = "${SERVICE_KEY}" }
```

Unknown server keys are rejected. Commands run with the invoking user's privileges. Relative paths use the invocation's working directory. Replacing `textllm.mcp` with an override replaces the entire server array. See [MCP tools](mcp.md) for execution, context, and interruption behavior.

For setup troubleshooting, `-v` shows connection and discovery progress. Use `-vv` to show underlying MCP exception tracebacks and forward stdio server stderr live. Enable the server's own verbose flag in `command` if needed; textllm does not add flags automatically. Diagnostics stay out of model requests and conversation Markdown.

### Execution Limits: `[textllm.tools]`

| Key | Default | Meaning |
| --- | --- | --- |
| `max_rounds` | `20` | Maximum complete model/tool rounds, followed by one additional model request with tools disabled for an answer or continuation checkpoint. |
| `max_calls` | `100` | Maximum executed tool calls in the invocation. Reaching the budget triggers the final request early; an oversized batch is rejected as a whole. |
| `timeout` | `60` | Timeout in seconds per MCP operation, including connection/discovery and calls. |
| `max_result_chars` | `100000` | Maximum model-facing tool result size. Oversized results produce an error result rather than silent truncation. |
| `max_context_chars` | `1000000` | Maximum serialized history plus provider settings, including definitions, before each conversational model request. Applies even without MCP; measures characters, not tokens. |

All values must be positive finite numbers; all except `timeout` must be integers. Booleans and unknown limit keys are rejected. These limits do not replace provider output-token limits.

`max_rounds = 10` allows ten complete model/tool rounds and then an eleventh model request with tools disabled. If the model answers earlier, no extra request is made. The final request preserves current-loop context and asks for either an answer or a useful continuation checkpoint; its instruction is documented in [MCP final-request behavior](mcp.md#final-request-at-the-tool-budget). It remains subject to the context budget and normal provider/transport failures.

## Environment Variables

All environment settings listed below can be exported in your shell or set as `NAME=value` entries in an environment file: the discovered `.env`, a file selected by `TEXTLLM_ENV_PATH`, or a file passed with `--env PATH`. This includes template directories (single path, path list, or JSON array), named registrations, the default template, model defaults, editor, and temporary storage. Set `TEXTLLM_ENV_PATH` before invoking textllm so it can locate that initial file.

The CLI starts with the process environment, then loads `TEXTLLM_ENV_PATH`, a python-dotenv-discovered `.env`, and `--env`, in that order, with later files overriding earlier values. Provider credentials and template lookup use the resulting environment. Environment files have python-dotenv's own `${VAR}` expansion rules; see [environment files and paths](template_defaults.md#environment-files-and-paths).

| Variable | Default | Purpose |
| --- | --- | --- |
| `TEXTLLM_ENV_PATH` | Unset | Additional environment file loaded before the discovered `.env` and `--env`. |
| `TEXTLLM_DEFAULT_MODEL` | `openai/gpt-5.5` | Runtime model fallback when omitted from TOML, and creation-time `{model}` value. The built-in template records this value. |
| `TEXTLLM_DEFAULT_TEMPERATURE` | `1.0` | Numeric value for `{temperature}` only. Does not inject a request temperature. The built-in template includes a commented temperature line. |
| `TEXTLLM_DEFAULT_HEADER_LEVEL` | `0` | Integer `0` through `6`; fallback for newly written role markers and `{header}`. |
| `TEXTLLM_TEMPLATE_FILE` | Unset (built-in template) | Template path or `@name` for new conversations; `--template` overrides it. |
| `TEXTLLM_TEMPLATE_DIR` | Unset | One directory, a platform-separated path list, or a JSON array of directory strings. First match wins; empty or `[]` disables discovery. |
| `TEXTLLM_NAMED_TEMPLATE_<name>` | Unset | Registers a template path; wins over a same-named directory entry. Names are case-sensitive. |
| `TEXTLLM_EDITOR` | `EDITOR`, then `vi` | Editor command for `--edit`, including arguments parsed with POSIX shell-style splitting. |
| `EDITOR` | `vi` | Fallback when `TEXTLLM_EDITOR` is absent. |
| `TEXTLLM_TEMP_DIR` | Python's system temporary directory | Base for `textllm-<user>/state.json` and `textllm-<user>/conversations/`. An empty value uses the default. Relative paths use the working directory; `~` is expanded for this setting. |
| `TEXTLLM_TEST_MODE` | Disabled | Internal deterministic fake-model switch when exactly `1`; intended for tests, including subprocesses. |

The user suffix is the numeric UID where available, otherwise a hash of the username. Regular and temporary continuation pointers are separate and global across working directories. Changing the temporary base changes where `-c` looks for both pointers. Python's temporary-directory selection also respects platform conventions such as `TMPDIR`, `TEMP`, and `TMP`.

Provider authentication variables are handled by any-llm, for example `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, and `OPENROUTER_API_KEY`. For OpenRouter Messages, textllm explicitly uses `OPENROUTER_API_KEY` unless `llm.api_key` is set. Provider-specific environment defaults are outside textllm's own option set.

`TEXTLLM_TEMPLATE_DIR` uses `:` on Unix or `;` on Windows between directories, or accepts a JSON array when its value begins with `[` after leading whitespace. Empty path-list entries are ignored; JSON entries must be nonempty strings. Use JSON for paths containing the separator, or `./[templates]` for a literal relative directory beginning with `[`. Later environment files replace the whole list. Detailed template listings show all shadowed paths. See [template directories](template_defaults.md#template-directories) for examples, errors, and compatibility details.

### Runtime References in TOML

`${NAME}` expands in every TOML string value, including nested tables/arrays, provider settings, local settings, and title overrides, after environment loading and settings merging. Keys and non-string values remain unchanged. Expansion occurs once; substituted text is not expanded again. `$${NAME}` produces literal `${NAME}`. Only names matching `[A-Za-z_][A-Za-z0-9_]*` are recognized; bare `$NAME`, shell expressions, and `~` are not expanded by this mechanism.

Every remaining reference must exist at execution, including unused title settings. References replaced by overrides need not exist. Values stay strings: an environment string cannot supply a TOML integer, boolean, table, or array. Template-only creation preserves runtime references without requiring them. Saved settings and conversation prose are not rewritten. See the [environment reference guide](../readme.md#environment-references-in-toml) for examples and limits.

## Templates and Placeholders

New conversations select `--template`, then `TEXTLLM_TEMPLATE_FILE`, then the built-in template. Existing conversations ignore template selection. `@name` resolves through `TEXTLLM_NAMED_TEMPLATE_<name>` before searching `<name>.md` in the configured directories in order (first match wins); registrations contain file paths, not aliases. A broken explicit registration does not fall back to the directory. Paths are relative to the working directory and do not receive shell or tilde expansion. Use `./@name` for a literal filename beginning with `@`.

| Placeholder | Creation-time value |
| --- | --- |
| `{AUTO_TITLE}` | `!!AUTO TITLE!!` |
| `{model}` | `TEXTLLM_DEFAULT_MODEL` |
| `{temperature}` | Numeric `TEXTLLM_DEFAULT_TEMPERATURE` |
| `{header}` | Hashes plus a space for the effective level, or empty at level `0` |
| `{now}` | Local timezone-aware ISO timestamp |
| `{version}` | `textllm-<version>` |

Every supported placeholder also accepts `!r` for Python-style representation, as in `{model!r}`. Double braces preserve a literal supported placeholder (`{{model}}` becomes `{model}`); unknown placeholders are unchanged. Substitution applies throughout templates, including TOML comments, but leaves `${NAME}` for runtime expansion.

The built-in template applies the effective heading level to initial markers. Explicit templates opt in using `{header}` and otherwise preserve literal markers. Heading precedence for creation is `--header-level`, invocation `textllm.header_level` override, template `textllm.header_level`, environment default, then `0`. See [template defaults](template_defaults.md) for naming rules, listing validation, and examples.

## Command-Line Reference

`textllm --help` shows the installed version's options. `python -m textllm` and the checkout's `python textllm.py` use the same CLI.

| Argument | Default | Behavior |
| --- | --- | --- |
| `filepath` | New unique `New Conversation.md` | Read an existing conversation or create one from a template. A directory creates a unique default filename inside it. Without prompt/edit options, creating a template returns without a model call. |
| `-c`, `--continue` | Off | Resume the last regular conversation when no path is given; with a path, require an existing file. |
| `-t`, `--temp` | Off | Create a UTC timestamp-named temporary conversation; `-t -c` resumes the last temporary conversation. Cannot combine with an explicit path. Ignores rename flags. |
| `-o TOML`, `--override TOML` | None | Repeatable invocation-only TOML overrides; later fragments win. |
| `--env PATH` | None | Additional environment file loaded last. |
| `--template PATH_OR_NAME` | Environment or built-in template | Select a template for new conversations. |
| `--list-templates` | Off | Load environment, list sorted quoted names, validate effective files, and exit. Repeat for paths, sources, and shadowed entries. Broken entries produce a nonzero status. |
| `--title auto\|only\|off` | `auto` | Generate a marked title, generate only the title, or skip title updates and renaming. |
| `--tokens none\|stderr\|note` | Local setting, then `none` | Override token-usage reporting. |
| `--header-level 0..6` | Local setting, then environment, then `0` | Override newly written role-marker heading levels. |
| `--require-user-prompt`, `--no-require-user-prompt` | Required | Require a final nonempty User prompt before chat. |
| `--rename`, `--move`, `--no-rename`, `--no-move` | Context-dependent | Rename Markdown from the title, avoiding collisions. Defaults on for a new implicit filename or directory target, off for explicit files or continuation. Temporary chats disable renaming. |
| `--prompt TEXT` | Empty | Append prompt text before execution or editing. |
| `--stdin` | Off | Append stripped stdin after `--prompt`. `--prompt -` does not read stdin. |
| `--edit` | Off | Open the configured editor after adding supplied prompt text; requires a file modification to proceed. |
| `-q`, `--quiet` | INFO logging | Repeat to reduce logging to WARNING, then ERROR. Does not suppress answers or explicit stderr usage/reasoning output. |
| `-v`, `--verbose` | INFO logging | Increase logging to DEBUG; repeat (`-vv`) for raw MCP exception details and live stdio server stderr. Combines with quiet flags by occurrence count; `-vv -q` behaves like `-v`. |
| `--version` | N/A | Print version and exit. |
| `-h`, `--help` | N/A | Print usage and exit. |

## Common Provider Settings: `[llm]`

textllm forwards provider parameters to the selected any-llm API after removing local settings and splitting `model`. There is no closed list of supported provider keys. Acceptance, defaults, ranges, and combinations depend on the installed any-llm version, provider, endpoint, and model. Do not copy an entire parameter set between backends without checking support.

| Setting | Applicable backend | Purpose |
| --- | --- | --- |
| `model` | All | Prefer `provider/model`; `provider:model` also works. The first slash or colon separates the provider from the remaining model ID, preserving upstream namespaces such as `openrouter/anthropic/...`. |
| `api_base` | All, adapter-dependent | Custom endpoint root; use `api_base`, not `base_url`. See [custom endpoints](api_base.md). |
| `api_key` | All, adapter-dependent | Explicit credential; prefer environment variables or `"${CHAT_API_KEY}"` over a saved literal. |
| `temperature`, `top_p` | Model-dependent | Sampling controls. Omit unsupported controls, especially for reasoning models. No temperature is injected by textllm. |
| `max_tokens`, `max_completion_tokens` | Completion, provider-dependent | Output allowance; the accepted name depends on the provider/model. |
| `max_output_tokens` | Responses | Output allowance including reasoning where applicable. |
| `max_tokens` | Messages | Required by textllm's Messages adapter. Includes exposed thinking as applicable. |
| `stop` | Completion, provider-dependent | Stop sequences. Messages uses `stop_sequences` instead. |
| `reasoning_effort` | Completion, provider-dependent | any-llm's normalized reasoning-effort control. |
| `reasoning` | Responses | Provider-native reasoning object, commonly `effort` and optional `summary`. |
| `thinking`, `output_config` | Native Messages, model-dependent | Thinking configuration and output/effort controls. |
| `system` | Messages | Additional system text placed before Markdown System/Developer blocks. Prefer Markdown for the usual system prompt. |
| `tools`, `tool_choice` | Backend/provider-dependent | Provider tool declarations and selection policy; MCP definitions are added separately by textllm. Tool schemas differ between APIs. |
| `max_tool_calls` | Responses, provider-dependent | Provider-hosted tool-call limit; distinct from local `textllm.tools.max_calls`. |
| `response_format` | Completion, provider-dependent | Structured/JSON output format. Responses uses its native `text.format` shape where supported. |
| `extra_body` | Adapter-dependent | Additional provider body fields, such as OpenRouter routing options. |
| `stream_options` | Completion, provider-dependent | Streaming options; textllm forces `include_usage = true` when usage reporting is enabled. |

textllm supplies conversation input and streaming itself. Do not configure `messages`, `input_data`, or `stream` in TOML. It reads Markdown history on each new user turn and keeps native tool context only during the active invocation; provider-side conversation storage and `previous_response_id` are not its continuation mechanism.

### Backend Examples

Completion with a local OpenAI-compatible endpoint:

```toml
[llm]
model = "openai/your-served-model"
api_base = "http://localhost:8000/v1"
temperature = 0.3
max_tokens = 2000

[textllm]
backend = "completion"
```

Responses with an output limit and optional returned summary:

```toml
[llm]
model = "openai/gpt-5.5"
max_output_tokens = 4000
reasoning = { effort = "medium", summary = "auto" }

[textllm]
backend = "responses"
reasoning_summary = "block"
```

Native Messages (replace the model with one supporting the chosen thinking mode):

```toml
[llm]
model = "anthropic/your-model"
max_tokens = 8000
thinking = { type = "adaptive" }
output_config = { effort = "medium" }

[textllm]
backend = "messages"
reasoning_summary = "block"
```

For OpenRouter Responses, use the complete catalog ID after `openrouter/`. For OpenRouter Messages, textllm uses Anthropic transport against `https://openrouter.ai/api` with `OPENROUTER_API_KEY`; explicit `api_base` and `api_key` override those defaults. Other providers may expose a Messages compatibility bridge rather than native Messages features.

See [reasoning and hosted-tool examples](reasoning_and_tools.md), [prompt caching](prompt_caching.md), and [MCP configuration](mcp.md). Provider parameter references are maintained by [any-llm](https://docs.mozilla.ai/any-llm/), [OpenAI Responses](https://developers.openai.com/api/reference/resources/responses/methods/create), and [Anthropic Messages](https://platform.claude.com/docs/en/api/messages/create). These describe provider capabilities; the selected any-llm adapter and model must also support them.
