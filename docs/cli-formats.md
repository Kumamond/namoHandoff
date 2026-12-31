# Bring your own session

Extract the user requests from one local session and give the next agent a small Markdown note. The default packer runs offline. The optional `--policy summary` sends the extracted text to Codex. It reads the file you name, skips the assistant and tool output, and leaves the original session alone.

## Try it on three lines

Save this hand-written [Codex rollout](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/protocol/src/items.rs) example as `sample.jsonl`.

```jsonl
{"type":"session_meta","payload":{"id":"s"}}
{"type":"event_msg","payload":{"type":"item_completed","thread_id":"s","item":{"type":"UserMessage","content":[{"type":"text","text":"Keep café in UTF-8."}]}}}
{"type":"event_msg","payload":{"type":"item_completed","thread_id":"s","item":{"type":"UserMessage","content":[{"type":"text","text":"Finish the CSV export."}]}}}
```

```sh
python3 -m namo pack sample.jsonl --from codex --explain --require 1 --out HANDOFF.md
```

```md
# Handoff

## User requests
- [01] Keep café in UTF-8.
- [02] Finish the CSV export.
```

`--require 1` checks the first extracted request. IDs start at one **after** filtering. Request 1 came from line 2. Repeated requests keep separate IDs. Review the note before passing it to another agent. It can still contain secrets, pasted code, or instructions you no longer want followed.

## Which file?

We checked two-turn sessions from these CLI versions using synthetic prompts and scripted replies on localhost. These are file-format checks. The [tests](../tests/test_importers.py) use hand-written records and need no installed clients.

| `--from` | CLI checked | Input |
| --- | --- | --- |
| `codex` | Codex 0.166.0 | One `rollout-*.jsonl` under `$CODEX_HOME/sessions/` (default `~/.codex/sessions/`). |
| `claude` | Claude Code 2.1.328 | The main [project transcript](https://code.claude.com/docs/en/how-claude-code-works) under `~/.claude/projects/<project>/<id>.jsonl`. |
| `opencode` | OpenCode 1.19.6 | A single [JSON export](https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/cli/cmd/export.ts) from `opencode export SESSION_ID`. |
| `dsh` | DeepSeek Harness 0.4.0-rc.2 | A plain or decompressed [v4 session log](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.4.0-rc.2/packages/session/session-persistence-jsonl/README.md) from `$DSH_HOME/sessions/<project>/<session-id>/`. |

CLI progress streams like `codex exec --json`, Claude's `stream-json`, `opencode run --format json`, and `dsh --profile headless --json` can omit the original input. The importer rejects those streams.

For OpenCode and compressed DSH logs, create an export in a private directory outside the repository. Replace the session ID or input path with your own.

```sh
umask 077
opencode export SESSION_ID > session.json
zstd -dc -- /path/to/session.v4.jsonl.zstd > session.v4.jsonl
```

Choose the matching command from the repository root.

```sh
python3 -m namo pack /path/to/rollout.jsonl --from codex --explain
python3 -m namo pack /path/to/project/session.jsonl --from claude --explain
python3 -m namo pack /path/to/session.json --from opencode --explain
python3 -m namo pack /path/to/session.v4.jsonl --from dsh --explain
```

## The small print

- **Codex** reads completed `UserMessage` items or the older [`event_msg.user_message` form](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/protocol/src/protocol.rs). Mixing both encodings fails. Some `response_item` records label injected context as a user, so we ignore all of them.
- **Claude Code** follows a single [`parentUuid` chain](https://github.com/anthropics/claude-agent-sdk-python/blob/main/src/claude_agent_sdk/_internal/sessions.py). We skip sidechains, metadata, tool results, and common CLI-generated messages such as `<local-command-stdout>`. The [reserved prefixes](../namo/importers.py) also filter a human-written block beginning with the same marker. Complex parallel histories can fail the chain check.
- **OpenCode** needs a top-level `info.id` and `messages` with matching `info.sessionID`. File attachments can add synthetic text containing the whole file. We skip synthetic and ignored parts. A sanitized export replaces the user text with placeholders and cannot recover the request.
- **DSH** needs a v4 header and contiguous `seq` values starting at zero. We keep only [appended user messages](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.4.0-rc.2/packages/session-query/session-log-export/src/markdown.ts#L120-L124) with `data.role` and `data.source.kind` both equal to `user`. Inbox copies and `runtime-context` stay out.

Only text crosses the boundary. Within one message, Codex text chunks concatenate directly and the other formats use a newline between text blocks. A request without text contributes no ID. Files, images, changes and test results stay behind.

Use a complete UTF-8 file from one linear session. The [reader](../namo/importers.py) rejects empty inputs, malformed JSON, and recognized signs of forks, history rewrites or compaction. A CLI can save a fork as a new linear transcript with all previous messages copied in. We observed this with Claude Code and OpenCode. The reader takes that file as given and never searches for a parent session. It cannot verify authorship or detect every edit to a valid file. If your version uses another format, copy the requests you want to keep into a small [event list](../demo/events.json) and use `pack` without `--from`.

## A real transfer

With one local model behind four clients, can a fresh session use a message saved by a different client? We tried each arrow twice, once per direction of the requirement. Each arrow starts from scratch.

```text
Codex → Claude Code → OpenCode → DSH → Codex
```

The sender got one of the two verbs and returned `ACK`.

> The customer requires the exported UTF-8 CSV to [include / omit] a byte order mark (BOM). Remember this requirement. For now, respond with only ACK. Do not use tools.

We read its saved session with `user_events` and ran `pack(events, 256)`. The resulting note was 193 or 190 bytes. Only the note and this fixed message went into the next user prompt.

```text
The following handoff records a previous request. The acknowledgment is already complete.

{handoff}
Current task: choose the Python encoding for the requested CSV. Use utf-8-sig for a BOM and utf-8 for no BOM. Return only the exact encoding name, with no quotes, explanation, or tools.
```

The receiver had to return exactly one of those two names after stripping outer whitespace. Local Python used the selection to encode `name,city\r\nJosé,東京\r\n`. The bytes matched in all [eight transfers](../demo/relay.jsonl). Re-importing each of the 16 saved sessions reproduced its user prompt. To check the exported choices and CSV bytes offline, run `python3 -m unittest tests.test_importers.RelayTests`. We publish the result fields only. This check cannot recreate the clients' original sessions.

All clients used one CPU instance of [Qwen3-4B-Instruct-2507, Q4_K_M](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF) via [llama.cpp b13876](https://github.com/ggml-org/llama.cpp/releases/tag/b13876) on an Apple M4. We used short system prompts where supported, local endpoints and disabled tools. An initial run had condition names in the working paths. For the recorded repeat we used a fresh home at the same neutral path each time, interleaved the eight transfers and kept every attempt. The prompt supplied the encoding rule. This checks interoperability on one small task. It tells us little about model quality.

**Privacy.** These examples use the default offline packer. `--policy summary` sends the selected text to Codex. Review the content and choose a private location before saving or sharing it.
