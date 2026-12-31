# What crossed the reset?

Five recordings are included. They cover the original demo, two more receivers using the same snapshot, the reverse instruction and the paired benchmark. All used the Stockroom exercise, macOS on Apple silicon, Python 3.12.0 and Codex CLI 0.166.0 on 2026-12-31. The model was the signed-in CLI default, with low reasoning effort. The CLI did not report a pinned model revision in its turn events. The recorded actions and bytes are reproducible offline. A new model run may differ.

## 1. The three-byte demo

Run `python3 -m namo replay --record demo/live.json --verify`.

The [first request](../demo/live.json) contains the user's BOM requirement before A writes any code. A chooses to write [catalog.py](../demo/catalog.py). Its 48 public checks produce a 5,025-byte log. The controller appends a neutral request to finish the export and closes A. No user or company repository was used.

The host copies the same three project files to a new temporary directory for each receiver. The fourth file is HANDOFF.md. At the application boundary we [construct B's first prompt](../namo/context.py) from the same tool instructions, file names, SPEC.md, the exporter stub and that packet. The agent can also request catalog.py. Neither a previous message list, a session ID, a policy label nor an answer key is provided. The CLI itself has its own system instructions.

B writes exporter.py. Public tests accept the supported CSV formats. A different process compares five exports against the requested format byte for byte, including empty inventory, quoted Unicode text, duplicate SKUs, multiline fields and many pages. There is no repair after seeing this verdict.

The [40-byte result](../demo/tail.csv) and [43-byte result](../demo/structured.csv) use exactly the same bytes after the BOM. You can check this without running any generated code.

```sh
python3 - <<'PY'
from pathlib import Path
plain = Path("demo/tail.csv").read_bytes()
marked = Path("demo/structured.csv").read_bytes()
assert marked == b"\xef\xbb\xbf" + plain
print(plain[:6].hex(" "), marked[:6].hex(" "))
PY
```

### One byte less

We held the [demo's A session](../demo/live.json) fixed and made two more Codex calls, each in a fresh B process. Both runs used the structured packer. You can rerun the saved programs offline.

```sh
python3 -m namo replay --record demo/budget-241.json --verify
python3 -m namo replay --record demo/budget-242.json --verify
```

| Budget | Actual bytes | Source events in the note | Encoding chosen | Customer checks |
| ---: | ---: | --- | --- | ---: |
| [241](../demo/budget-241.json) | 198 | 05, 03, 04 | utf-8 | 0/5 |
| [242](../demo/budget-242.json) | 242 | 02, 05 | utf-8-sig | 5/5 |

At 241 bytes the packer has room for the final instruction, the edited filename and the last test result. At 242 the earlier customer message fits and takes priority over both metadata entries. The **budget** changed by one byte. The note changed by 44 bytes and its contents changed too. Each process passed all four public checks. This is a single observation at each setting. We did not estimate success probabilities.

### Reverse the instruction

For a separate [standalone run](../demo/reverse.json), the customer explicitly forbids the BOM. We ran `start --case bom-off`, copied just the four checkpoint files, and called `resume` on that copy. The 459-byte handoff led B to choose UTF-8 without a BOM. The receiver passed all four public checks and the independent verifier passed all five customer checks. Use `python3 -m namo replay --record demo/reverse.json --verify` to check the saved result.

## 2. The paired regression run

Run `python3 -m namo replay --all --verify`.

For the [paired recording](../demo/run.json), A performs the merge once, without knowing which export a customer will request. The harness inserts one scripted user message before the last merge test log in the saved event stream. All 48 independent B sessions use the same base. There are 12 distinct requests, each run once per strategy. The first experiment above was run separately with the requirement present from the outset.

| Pair | Default request | Opposite request | Tail, both | Summary, both | Structured, both | Full, both |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| BOM | absent | present | fail | pass | pass | pass |
| Header | present | absent | fail | pass | pass | pass |
| Delimiter | comma | semicolon | fail | pass | pass | pass |
| Record terminator | CRLF | LF | fail | pass | pass | pass |
| Quoting | minimal | all | fail | pass | pass | pass |
| Field order | sku, name, qty | sku, qty, name | fail | pass | pass | pass |

All 12 tail prompts are identical. With no customer instruction left, B followed the defaults each time. This explains why the tail strategy gets half the single cases right and zero complete pairs. A format mismatch counts separately from a request for clarification or reaching the step limit. There were six format mismatches and no clarifications or step-limit exits.

The first three strategies have the same 4,096-byte UTF-8 ceiling on the **handoff text**. The full transcript is an uncapped reference. The shared repository and model instructions sit outside that budget. The structured method copies user messages, file names and test outcomes with source event numbers. The summary method spends a separate model call on each transcript. Both pass every pair in this fixture.

### What does the budget preserve?

```sh
python3 -m namo sweep --budget 192 224 241 242 4096 5247 5248
```

[`sweep`](../namo/sweep.py) rebuilds each customer conversation from the paired run's shared A and calls the actual packer. It counts notes containing the entire customer message as a literal substring, pairs where both messages survive in their respective notes, and distinct nonempty notes. A paraphrase can convey the same information. A pasted instruction can be ignored. This is why the sweep covers only the two deterministic, budgeted policies. It runs neither the receiver nor its Python code.

The structured packer first keeps all twelve requests at 242 bytes. A tail needs 5,248 bytes here. In the opening demo the customer speaks before A writes code, so the same Excel request needs 5,515 bytes of tail there. The positions differ by design.

### Model usage reported by the CLI

| Method | Handoff range in bytes | Calls | Input tokens | Cached input | Output tokens | Sum of call times |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Shared A | — | 1 | 13,400 | 0 | 96 | 11.40 s |
| Tail | 4,096 | 12 | 169,344 | 0 | 1,673 | 183.66 s |
| Summary | 590–1,200 | 24 | 332,525 | 0 | 3,861 | 343.21 s |
| Structured | 412–469 | 12 | 157,408 | 8,960 | 1,758 | 180.75 s |
| Full | 5,608–5,665 | 12 | 178,282 | 0 | 1,661 | 165.53 s |

The paired experiment used 61 calls, 850,959 input tokens and 9,049 output tokens. This includes provider instructions, CLI overhead and the cost of generating summaries. Cached input is a subset of input tokens. Call times include startup and network latency. Some independent trials overlapped, so these sums are not elapsed wall time. Every receiver wrote a passing public implementation on its first action. No explicit extra file reads, searches or repair turns were observed.

### Limits

This fixture deliberately pushes an early requirement outside a short tail. It tests information retention under a known failure mode. It says little about larger repositories, subtle reasoning, contradictory instructions or real-world context windows. A 4 KiB packet has ample room for the three user messages here. The deterministic packer could drop an older requirement when users themselves exceed that budget. An open question is how to preserve the active requirement when customers change their minds repeatedly.

## Continue a run

By default each live command starts in an empty directory. After an interruption, repeat the original `demo` or `bench` command with the same `--out`, budget and `--reuse`. Completed rows are marked `Reusing`. The report counts all calls in the selected recordings, including previously completed calls. Missing trials can still spend quota.

For example, after starting a benchmark in `runs/new`, this continues just one policy.

```sh
python3 -m namo bench --out runs/new --policies structured --reuse
```

The command checks the saved code against the session edits before grading and rebuilds `run.json` for the requested policies only. Other trial directories remain available. A partial or inconsistent checkpoint stops the run. Choose a fresh directory to change the budget or recover from inconsistent files.

Replay checks that the initial user messages match the scenario, actions match the number of model calls, the final event matches the reported status, and each included policy covers every paired case. Single-customer recordings carry their own case label. `--verify` additionally executes the saved final programs and compares check results. It cannot reconstruct a model-generated summary or prove the origin of a recording.

## Add a small test

1. Create two opposite customer requests in [grading.py](../namo/grading.py). Keep the answer out of the fixture files.
2. Make sure the public checker accepts either valid output, and the final grader distinguishes them.
3. Run both requests against the same base. Check that a tail packet loses the distinction and another strategy can preserve it. If the complete transcript fails, investigate the task before attributing the failure to memory.

The snapshot tests describe the bundled recording. When adding cases, generate a new recording with `python3 -m namo bench --out runs/new` and review its prompts and results before replacing the bundled data.

## Use the packer on your own events

Save a list of events in chronological order as `events.json`. Use a `role` and `text` for each event, plus `path` for writes. The structured method keeps user requests, the names of edited files and the last line of each test result. At the limit, it prefers recent user messages. It does not resolve conflicts between messages.

```json
[
  {"role": "user", "text": "Keep the existing column names."},
  {"role": "write", "path": "report.py", "text": "Updated the report writer."},
  {"role": "test", "text": "8 passed, 1 failed"},
  {"role": "user", "text": "Fix the empty report next."}
]
```

```sh
python3 -m namo pack events.json --budget 1024 --explain > HANDOFF.md
```

The default packer runs locally. `--explain` prints the size and exact text matches for each user message to stderr. Only the UTF-8 handoff goes into the file. Repeated text can match more than one event. The structured packer only includes complete entries. If even the latest request cannot fit, increase the limit. A very small budget can produce a different note from older versions that clipped partial entries.

Choosing `--policy summary` sends the event text to the configured Codex model. `--policy full` returns the entire transcript regardless of budget. Remove private data before sharing any handoff or recording. The built-in coding loop and grader are specific to Stockroom.

## Execution

Plain replay and the default packer only inspect data. Live runs need a signed-in Codex CLI. The saved run used version 0.166.0. Run `codex login status` to check your local setup.

When executing a candidate, the [runner](../namo/runner.py) copies its Python files into a temporary directory, starts an isolated Python interpreter and passes inventory data over standard input. The parent process checks the output. A candidate has a five-second timeout. A Python exception during customer checks records a `runtime` failure and the benchmark continues. Standalone `resume` saves the session and returns a nonzero exit status if the agent asks for clarification or hits its step limit. The runner expects a standard Python installation and macOS `sandbox-exec` or Linux `bwrap`. Only macOS was tested.

If no supported sandbox is available, execution stops by default. On macOS or Linux, `--trust-code` permits unsandboxed execution when the sandbox tool is absent. Only use this option inside an environment you have already isolated. Treat generated programs and third-party recordings as untrusted until reviewed.
