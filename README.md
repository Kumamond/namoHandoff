# namoHandoff

A tiny coding agent you can stop halfway through a job. Give a fresh process the files and 4 KiB for a handoff. How much of the original request survives? [简体中文](README.zh-CN.md)

Here's the bug that makes this fun. Two agents wrote a CSV exporter. Both passed every public test. One forgot three bytes.

```diff
-    return output.getvalue().encode("utf-8")
+    return output.getvalue().encode("utf-8-sig")
```

The customer needed a UTF-8 byte order mark (`EF BB BF`) for an old copy of Excel. That request was right there in the conversation, just above 5,025 bytes of passing test output.

The [agent loop](namo/agent.py) is 59 lines of Python. If you're here for the memory experiment, start with [the four ways to pack a handoff](namo/handoff.py).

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

Open [demo/index.html](demo/index.html) locally for a step-by-step viewer in Chinese. The second tab shows the one-byte experiment below.

## try breaking it

Give the same agent **one byte less**. We kept A's work from the opening example, packed two new notes and ran a fresh Codex process once per budget.

| Budget | Note size | Excel request | Public tests | Customer checks |
| ---: | ---: | --- | ---: | ---: |
| [241 B](demo/budget-241.json) | 198 B | missing | 4/4 | 0/5 |
| [242 B](demo/budget-242.json) | 242 B | present | 4/4 | 5/5 |

Why does one extra byte of budget change the note size by 44 bytes? [`pack()`](namo/handoff.py) keeps the newest user message first. The previous one has to fit in full. At 241 bytes we keep “Please finish the export” and lose the part that tells us how. [Replay both attempts](docs/experiment.md#one-byte-less) or inspect the notes locally.

```sh
python3 -m namo pack demo/events.json --budget 241 --explain
python3 -m namo pack demo/events.json --budget 242 --explain
```

Look for `[02]`. You can also [pack your own event log](docs/experiment.md#use-the-packer-on-your-own-events). The explanation goes to stderr so you can pipe the note straight into a file.

Now try all twelve requests in the [paired exercise](docs/experiment.md#2-the-paired-regression-run). This part counts exact text matches. It never calls a model.

```sh
python3 -m namo sweep --budget 241 242
```

At 241 bytes the structured packer produces **12 different notes for 12 customers**. Only 11 contain the full request. The one missing? Our Excel customer. At 242 all twelve requests survive. The tail keeps none at either budget. [Read the sweep](namo/sweep.py)

Want to hack on it? Can you fit the requirement in 128 bytes? Try it on [both customers](namo/grading.py#L9-L10). Always adding a BOM will get you exactly halfway.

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
```

For a fresh benchmark, use an empty directory. This spends Codex quota (61 calls in the recorded run). To continue an interrupted run, repeat the command with `--reuse`.

```sh
python3 -m namo bench --out runs/new
```

Review code before executing it. Live runs, verification and some tests execute Python under macOS `sandbox-exec` or Linux `bwrap`. We tested on macOS. Use a disposable environment for untrusted code. [Execution details](docs/experiment.md#execution) · [MIT](LICENSE)
