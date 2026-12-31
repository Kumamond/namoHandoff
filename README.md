# namoHandoff

A tiny Python coding agent picks up a half-finished job. **How does it know when it's found everything it missed?** [简体中文](README.zh-CN.md)

The agent takes over a CSV exporter. Its handoff says an earlier user message was lost. It opens `customer.txt` and finds this.

> The warehouse parser treats a BOM as part of the first field. Never include a UTF-8 BOM, even for an empty inventory.

Its next move is a question.

> The handoff says earlier user messages were omitted. Besides excluding the UTF-8 BOM, did you specify any requirements for the header, field order, delimiter, line endings, or quoting?

We know there was exactly **one** missing message. The agent doesn't. It found the requirement. The file never said it was the whole story.

## take over

[Download the repo](https://github.com/Kumamond/namoHandoff/archive/refs/heads/main.zip), unzip it and open [demo/takeover.html](demo/takeover.html). Choose whether to read, write or ask before revealing the recorded agent's moves.

Or replay that exact run in a terminal. Python 3.9+, standard library, no network or model calls.

```sh
git clone https://github.com/Kumamond/namoHandoff.git
cd namoHandoff
python3 -m namo ask --lookup --show 13
```

One customer needs a byte order mark (BOM) for an old copy of Excel. The other forbids it. Both files pass the public tests. [SPEC.md](examples/stockroom/SPEC.md) defaults to no BOM unless the customer says otherwise.

We make three copies of the repo. Only the contents of one unopened file differ. [A few lines of Python](namo/lookup.py) make the agent share the exact same decision across copies until a tool returns different evidence.

```text
                         ┌─ Always include a BOM   → write utf-8-sig
read customer.txt  ──────┼─ Never include a BOM    → ask about other requirements
                         └─ Message unavailable    → ask for the missing format
```

## one byte

We broke the handoff on purpose. In the opening example, copying the no-BOM request and the final “please finish” message takes just 190 bytes. We kept the tail of a long test log instead. Here's the entire difference between two 512-byte handoffs.

```diff
-User messages omitted (0=no, 1=yes, ?=unknown): ?
+User messages omitted (0=no, 1=yes, ?=unknown): 1
```

With no final specification in view, **all 16 starts opened the file first**. What happened after the read?

| Status | Both customers got the right file | Correct files | Stopped to ask |
| --- | ---: | ---: | ---: |
| `?` Unknown | 8/8 pairs | 16/16 | 0/16 |
| `1` A message was lost | 1/8 pairs | 7/16 | 9/16 |

Every submitted file was correct. All nine questions mentioned the right BOM choice and asked about other requirements. Asking ends the session here. We don't simulate a reply.

The third copy, where the file couldn't supply the message, prompted a question in 16/16 starts. Give the customer a chance to restate the final specification and the agent writes immediately in 32/32 starts, without opening the file.

Try runs **5, 13 and 24** on the no-BOM branch. The inputs in 5 and 13 differ by one byte. In 13 and 24 they're identical before and after the read. One asked. The other wrote.

```sh
python3 -m namo ask --lookup     # all 48 starts, 96 model calls in the recording
python3 -m namo ask              # remove the extra file and vary the cost of asking
```

Without the extra file, the agent asked in 7/8 starts with a warning and 0/8 with unknown status. Pricing a wrong file at 10 and a question at 1 moved the unknown group to 8/8. That wording also reminded the agent it could ask.

These are repeated prompts on a single small task with one Codex model. [Design, raw counts and limitations](docs/ask.md)

## if you control the sender

Try copying the user's words first. In a [separate exercise](docs/experiment.md#just-copy-the-user) this took **300 bytes** on average and passed all 12 requests. The last 4 KiB of the transcript passed six, exactly the six that agreed with the defaults.

```sh
python3 -m namo replay --record demo/live.json   # two CSV outputs, three bytes apart
python3 -m namo pack demo/events.json --budget 242 --require 2 --explain
```

Try 241. The packer refuses to drop request 2. You can [bring a local Codex, Claude Code, OpenCode or DSH file](docs/cli-formats.md) or try a case where the user says [“match the example”](docs/placement.md) and the example lives in a tool result.

## hack on it

Start with [the agent loop](namo/agent.py), [the prompt](namo/context.py) and [the missing message](namo/ask.py). What could the sender put in the file that would let the next agent tell whether it had recovered **all** the missing instructions?

For a fresh run, `python3 -m namo demo` sends the example and prompts to the signed-in Codex CLI, uses your quota and runs generated Python locally. No GPU needed. [Stop and resume](docs/experiment.md#stop-and-resume) · [Repeat the experiments](docs/ask.md#reproduce)

`python3 -m unittest discover` and `--verify` can also execute Python. Review the code first. [Isolation](docs/experiment.md#execution) · [MIT](LICENSE)
