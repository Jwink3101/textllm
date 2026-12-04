# Changelog

## 0.14.0 (2026-12-04)

Removed MCP sidecars

- Keep MCP calls, results, and native reasoning in memory only during the active tool loop. Subsequent user turns use saved Markdown conversation text.
- Raise default MCP limits to 20 complete model/tool rounds and 100 calls. After the execution budget, make one additional request with tools disabled for an answer or a continuation checkpoint; `max_rounds = 10` permits ten full rounds plus an eleventh model request. See [final-request behavior](docs/mcp.md#final-request-at-the-tool-budget).

## 0.13.1 (never released)

- Add opt-in MCP diagnostics at `-vv`: underlying exception tracebacks and live stdio server stderr. Normal verbosity and `-v` keep raw diagnostics suppressed; server verbosity flags remain configured separately. See [MCP logging](docs/mcp.md#call-logging).
- After writing a new Assistant, Reasoning, or Note block, keep a trailing User block at every streamed file flush, so the last flushed output stays well-formed if cleanup stalls or the process exits without running finalizers. Calls that write no new block leave the file unchanged, including on errors.
- Accept multiple template directories in `TEXTLLM_TEMPLATE_DIR` as a platform-separated path list or JSON array. The first matching template wins; explicit registrations retain precedence. Detailed template listings show shadowed paths across directories. See [template directories](docs/template_defaults.md#template-directories) for syntax and paths requiring JSON.

## 0.13.0 (2026-11-24)

MCP:

- Connect MCP servers using a URL or command, with optional `bearer_token` authentication supplied literally or through `${NAME}` environment references. Available tools can be called across completion, Responses, and Messages backends.
- Add a shared tool-execution and in-memory native-context layer, providing a foundation for future tool integrations beyond MCP.
- Add MCP example templates and progress logs showing when tools run. See [MCP tools](docs/mcp.md) for setup and usage.

Other:

- Expand `${NAME}` environment references throughout TOML configuration, including provider, local, title, nested, and override settings; creating a template does not require those variables to be set. See [environment references](readme.md#environment-references-in-toml) for escaping, types, and execution-time requirements.
- Fix missing answers in some Responses/Messages streams, and leave a User block after failed or interrupted chat attempts.
- Standardize OpenAI examples and templates on `openai/gpt-6-luna` and Anthropic examples on Claude Haiku 5.5, including OpenRouter routes.

Minor:

- Show only names with `--list-templates`; repeat the flag to include paths, sources, and shadowed entries.
- Fix reasoning summaries requested with `reasoning_summary = "stderr"` being suppressed by logging verbosity.

## 0.12.0 (2026-11-24)

- Comment out temperature in the built-in template so new conversations use the provider default. Keep the rendered environment value (default `1.0`) available to uncomment; custom template placeholders remain supported.

- Namespace provider settings under `[llm]`, keeping local behavior under `[textllm]`. Legacy root-level settings remain supported with one deprecation warning per invocation; explicit `[llm]` values win within a settings source, and later command-line overrides still win across sources.
- Update built-in and example templates, add a settings migration guide, and consolidate historical backend migration guides.

## 0.11.1 (2026-11-23)

- Replace SQLite continuation state with `state.json`, written atomically with one-space indentation and no locks. Concurrent updates may overwrite each other; existing SQLite pointers are not migrated.
- Add `$TEXTLLM_TEMP_DIR` to select the base directory for temporary conversations and continuation state, including through environment files.

## 0.11.0 (2026-11-19)

- Add `-c` / `--continue` to resume the last regular conversation across working directories, tracking textllm renames with disposable SQLite state. An explicit filename with `--continue` must already exist.
- Add `-t` / `--temp` for conversations stored in a private system temporary directory with compact ISO 8601 UTC filenames with microsecond precision, ignoring rename flags. `--temp -c` resumes the last temporary conversation independently of regular chats; paths are logged before model calls so files can be recovered or kept.
- Add repeatable `-o TOML` / `--override TOML` settings for one invocation, recursively merging tables without a new dependency. Later fragments win, arrays replace, and explicit dedicated flags take precedence. Overrides apply consistently to chat, automatic titles, and local output behavior without rewriting saved TOML.
- Group `--help` options into conversation files, settings and templates, response settings, prompt and editor, and verbosity sections.

## 0.10.3 (2026-11-06)

- Add optional web-search and prompt-caching example templates for OpenAI, Anthropic, and OpenRouter, with selection and provider setup guidance.
- Support double-brace escapes for literal template placeholders, so `{{temperature}}` renders as `{temperature}` in generated conversations.
- Keep console logs, including web-search status updates, on their own line when they interrupt streamed output, without adding unnecessary blank lines.
- Stop injecting a default temperature into conversations that omit it, across all backends and automatic titles. `TEXTLLM_DEFAULT_TEMPERATURE` still fills template placeholders for new conversations; remove or comment out the temperature setting for models that reject it.
- Generate automatic titles from native user/assistant history with dedicated title instructions and a final title request, replacing the original system/developer instructions.

## 0.10.2 (2026-11-06)

User Facing:

- Add named templates through `--template @name`, `TEXTLLM_NAMED_TEMPLATE_<name>`, and `TEXTLLM_TEMPLATE_DIR`, plus `--list-templates` for discovery and validation. `TEXTLLM_TEMPLATE_FILE` also accepts `@name`; literal paths beginning with `@` now need a path prefix such as `./`.
- Apply the effective header level to the built-in template's initial role markers and add an opt-in `{header}` placeholder for explicit templates.

Backend:

- Split the implementation into focused package modules while preserving public imports and the `textllm` command. Keep root `textllm.py` as a launcher for the local development checkout and add `python -m textllm` support.

## 0.10.1 (2026-09-26)

- Stream provider-returned reasoning into local-only `Reasoning` blocks in event order, allowing reasoning and assistant blocks to alternate while keeping standard output answer-only.
- Accept role separators as level 1 through 6 Markdown headings and add `[textllm].header_level`, `$TEXTLLM_DEFAULT_HEADER_LEVEL`, and the overriding `--header-level` CLI option for newly written markers.

## 0.10.0 (2026-09-13)

- Added local-only `--- Reasoning ---` blocks and use them for selected provider-returned reasoning summaries. The `reasoning_summary = "block"` selector replaces `reasoning_summary = "note"`.

## 0.9.3 (2026-09-04)

- Fix AGAIN for missing attachments or includes. Now more robust to spaces in the names.

## 0.9.2 (2026-09-04)

- Fix for missing attachments or includes

## 0.9.1 (2026-09-04)

- Added Markdown-native file directives: `@attach` sends a file as a provider attachment and `@include` places a local UTF-8 text file in the user prompt. Both support optional descriptions and Markdown reference links; `@attachment` remains an alias for `@attach`. Use in link text: `[@include note](path/to/note.md)`
- Added attachment debug logging for directive detection, reference resolution, MIME detection, loading, and Responses/Messages conversion. Payload contents are not logged.

## 0.9.0 (2026-09-03)

- Added an opt-in any-llm Responses backend with normalized streaming events.
- Added an opt-in any-llm Messages backend, including native Anthropic and OpenRouter Messages transports, thinking, hosted web-search citations, system/developer conversion, image inputs, and usage events.
- Added OpenAI and OpenRouter hosted web search, Markdown URL sources, and optional local-only reasoning summaries.
- Added reasoning and provider configuration examples for OpenAI, Anthropic, and OpenRouter.
- Prevented automatic-title calls from invoking configured tools or retaining tool choice and added title-specific provider overrides.
- Required any-llm 1.27.0 or newer for native OpenRouter Responses support.

## 0.8.2 (2026-09-02)

- Added local-only `--- Note ---` blocks, which remain in conversation files but are excluded from chat and automatic-title model requests.

## 0.8.1 (2026-06-06)

- Do not print an Assistant block until tokens start to stream

## 0.8.0 (2026-06-05)

- Replaced LiteLLM with any-llm for streamed model calls.
    - The move to LiteLLM turned out to add a lot of additional time to import so I moved to any_llm. As per the next bullet, should be an easy migration
- Accepted both `provider/model` and `provider:model` model settings
- Stream tokens to the file at the same time rather than afterwards

## 0.7.1 (2026-05-27)

* *Minor*: Remove LiteLLM messages when streaming

## 0.7.0 (2026-05-25)

**Potentially Breaking Change!!!**

- Replaced LangChain with LiteLLM for streamed model calls
- Changed model settings to LiteLLM-style strings such as `openai/gpt-5.5`
- Removed `--stream` and `--no-stream`; chat responses now always stream to stdout while being written to the file
- Added `--- Developer ---` role support and local adjacent same-role message merging
- Kept text-only assistant persistence while preserving image input support
- Moved secondary docs into `docs/` and added a LiteLLM migration guide and roadmap
- Modernized packaging into `pyproject.toml`, removed `setup.py`, and updated runtime dependencies to `litellm` and `python-dotenv`

## 0.6.3 (2026-05-24)

- Added public docstrings and refreshed documentation formatting
- Updated README examples for the current default model and template

## 0.6.2 (2025-06-13)

- Title calls now use the same settings

## 0.6.1 (2025-03-09)

- Better handle the white-space in the input file.

## 0.6.0 (2025-02-14)

- Fixed bug with reading stdin and launching editor
- Added `--stdin` instead of `--prompt -` so that you can do both
- Changed `--silent` to `--quiet`
- Added "Created with {version} at {now}" to the template and those are now fillable

## 0.5.1 (2025-02-13)

- The environment is now loaded dynamically. This means that you can specify an environment file with textllm settings as well (except for the `$TEXTLLM_ENV_PATH` obviously)
- Adds `loads()` to help parse the file into a dictionary

## 0.5.0 (2025-02-05)

Introduces (and tests) the ability to parse Markdown images

## 0.4.1 (2025-02-05)

- Introduced `$TEXTLLM_DEFAULT_MODEL` and `$TEXTLLM_DEFAULT_TEMPERATURE` to control default behavior for *both* new template files and if it's not set
- Introduced `$TEXTLLM_TEMPLATE_FILE` to specify a new template file. Does *not* include `$TEXTLLM_DEFAULT_MODEL` and `$TEXTLLM_DEFAULT_TEMPERATURE`

## 0.4.0 (2025-02-05)

- Removed environment settings `$TEXTLLM_AUTO_RENAME` and `$TEXTLLM_STREAM` because as I use it, I don't see the utility. `--rename` default is based on whether a file is specified. There is little reason to universally set --no-stream.

Shortened the default system prompt and cleanup help message

## 0.3.0 (2025-02-05)

- Made specifying a filename optional. Instead, will create a new file. If an *existing* directory is specified, will create the new file there.
  - `--rename` defaults to True if a new file is created. Still defaults to `$TEXTLLM_AUTO_RENAME` otherwise which itself defaults to False
- Removed `--create` setting. Specifying a new file is all that is needed.
- Removed the double `--edit` where it opened up again. I think it's not worth it. Better to just have the user submit again.

## 0.2.0 (2025-02-04)

- Changed default to `--stream`
- Added a tester. It's not perfect but it covers most cases

Minor:

- More robust parsing of settings

## 0.1.1 (2025-02-03)

(Bumping second digit. Should have done 0.1.0 instead of 0.0.5)

Added --env, documented options for environment files, and bug fixes.

## 0.0.5 (2025-02-03)

Made it so if you specify `--edit --edit`, it will create a recursive loop calling the editor after each chat too. This makes it *almost* like an interactive chat. To exit, just exit the editor without saving. Note that `--prompt` is only applied on the first round.

Also some documentation tweaks.

## 0.0.4 (2025-02-02)

- Added `--stream / --no-stream` to stream the model output to stdout in addition to the file.
- Added `--prompt` and `--edit` flags edit or add a new prompt.

The two above flags make it possible to treat textllm as a simple client without even opening the file!

Minor:

- Fixed bug that made textllm still rename a file.
- Decided to *remove* all of the commented models. They are added to the readme.

## 0.0.3 (2025-02-02)

More commented models in the template. Move to different numbering scheme

## 20250201.0.xx

These are the initial release but also in flux (the different .xx) as I work out kinks. Still. **BETA**
