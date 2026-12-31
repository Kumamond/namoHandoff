# namoHandoff

A tiny coding agent you can stop halfway through a job. Give a fresh process the files and 4 KiB for a handoff. How much of the original request survives? [简体中文](README.zh-CN.md)

Here's the bug that makes this fun. Two agents wrote a CSV exporter. Both passed every public test. One forgot three bytes.

```diff
-    return output.getvalue().encode("utf-8")
+    return output.getvalue().encode("utf-8-sig")
```

The customer needed a UTF-8 byte order mark (`EF BB BF`) for an old copy of Excel. That request was right there in the conversation, just above 5,025 bytes of passing test output.

The [agent loop](namo/agent.py) is 59 lines of Python. All four [handoff strategies](namo/handoff.py) fit in another 57.

## quick start

All you need for the replay is Python 3.9 or newer.

```sh
git clone https://github.com/Kumamond/namoHandoff.git
cd namoHandoff
python3 -m namo replay --record demo/live.json
```

The replay works offline with just the Python standard library. It ends with these four lines from a recorded Codex run.

```text
B   tail         4096 B   FORMAT   0/5   73 6b 75 2c 6e 61
    return output.getvalue().encode("utf-8")
B   structured    469 B   PASS     5/5   ef bb bf 73 6b 75
    return output.getvalue().encode("utf-8-sig")
```

Agent A merged the inventory pages. We then started B twice from the same code, with no previous chat messages. One copy got the last 4,096 bytes of the transcript. The other got [this 469-byte file](demo/HANDOFF.md). It quotes the user, names the changed file and keeps the last line of the test log.

Look at the [first CSV](demo/tail.csv) and the [second CSV](demo/structured.csv). After those three bytes they're identical. Now [reverse the request](demo/reverse.json) and the agent leaves the BOM out.

![Replay of the two handoffs, from the customer request to the first bytes of each CSV](demo/namoHandoff.gif)

For a step-by-step viewer in Chinese, open [demo/index.html](demo/index.html) in your browser after cloning.

## try breaking it

Here's a smaller experiment. Change the budget by **one byte**.

```sh
python3 -m namo pack demo/events.json --budget 242
python3 -m namo pack demo/events.json --budget 241
```

At 242 bytes the note still contains the Excel request. At 241 it disappears. Why? [pack()](namo/handoff.py#L13) gives the newest user message first dibs. The older message has to fit in full. So we keep “Please finish the export” and drop the part that tells us how.

That's a good place to start hacking. Can you keep the format requirement in 128 bytes? Try it on [both customers](namo/grading.py#L9-L10). Always adding a BOM will get you exactly halfway.

## run it live

For a fresh run, sign in to the Codex CLI and run

```sh
python3 -m namo demo
```

This calls the model again and runs the generated Python locally. It uses your Codex quota. The CLI picks the model unless you set `NAMO_MODEL`. The [example project](examples/stockroom) and prompts go to the model. No local GPU is needed.

To see the boundary yourself, stop after A, read the note, then start B in another terminal at the repo root.

```sh
python3 -m namo start --case bom-off --out runs/a
cat runs/a/checkpoint/HANDOFF.md
python3 -m namo resume runs/a/checkpoint --out runs/b
```

You can copy just `runs/a/checkpoint/` to the other process. It contains three project files and the note. The exact first prompt B saw is in `runs/b/session.json`. Standalone `resume` runs the public tests. `demo` also runs the [customer checks](namo/grading.py) after B has finished.

## why test in pairs?

We tried six pairs of opposite requests on one small repo. Include the header or omit it. Use commas or semicolons. And so on. A pair only counts if **both** customers get the right file.

```sh
python3 -m namo replay --all
```

| What B got | Mean bytes | Cases | Pairs | Model calls after A |
| --- | ---: | ---: | ---: | ---: |
| Last 4 KiB | 4,096 | 6/12 | 0/6 | 12 |
| Model summary | 767 | 12/12 | 6/6 | 24 |
| Structured note | 440 | 12/12 | 6/6 | 12 |
| Full transcript, uncapped | 5,636 | 12/12 | 6/6 | 12 |

All twelve truncated prompts were identical. Following the defaults got six cases right without remembering a single preference. That's why we count pairs.

A plain model summary worked just as well here. Copying user messages saved one model call per handoff. We deliberately made the log long enough to bury the request. This is one regression test with twelve variations, run once per strategy. [Setup, raw counts and limitations](docs/experiment.md)

## reproduce

```sh
python3 -m unittest discover -v
python3 -m namo replay --all --verify   # rerun the saved programs offline
python3 -m namo bench --out runs/new   # fresh model calls, 61 in the recorded run
```

Review code before executing it. Live runs, verification and some tests execute Python under macOS `sandbox-exec` or Linux `bwrap`. We tested on macOS. Use a disposable environment for untrusted code. [Execution details](docs/experiment.md#execution) · [MIT](LICENSE)
