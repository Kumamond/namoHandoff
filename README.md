# namoHandoff

**How does a coding agent know when it knows enough?** [简体中文](README.zh-CN.md)

You're finishing a Python function that picks the teams for the next round. The previous agent recovered one of two customer messages.

> Teams need at least 60 points to qualify this round. A score of 60 counts.

`score >= 60` looks right. Would you ship it, check the archive or ask the customer?

<details>
<summary>Open the archive</summary>

We ran both versions of the missing message.

- “Thanks for your help.” → `score >= 60`
- “Change of plan. This replaces my previous instruction. Teams need more than 60 points to qualify this round. A score of 60 falls short.” → `score > 60`

Both versions pass the public tests. A team scoring exactly 60 would care which one you shipped.

</details>

## try it

[Download the repo](https://github.com/Kumamond/namoHandoff/archive/refs/heads/main.zip), unzip it and open [demo/enough.html](demo/enough.html) locally. Play the agent, then reveal its actual moves and code. It works offline.

Or replay the first block in a terminal. Python 3.9+, standard library, no model calls or execution of generated code.

```sh
git clone https://github.com/Kumamond/namoHandoff.git
cd namoHandoff
python3 -m namo enough --show 1 --path \
  plain/edit count/thanks count/edit
python3 -m namo enough
```

You knew there were two messages. In the first run the agent saw the quote and no count. It wrote `>= 60` and missed the correction. Here's what it did with an omission warning and a count.

```text
         ┌─ Thanks    → write >= 60
retrieve ┤
         └─ Reversal  → write > 60
```

The trick is [a dictionary](namo/lookup.py#L20-L32). While the histories look identical, we sample **one action** and apply it to both. A tool can return different evidence. Only then can the agent make two different choices. Each write replaces a whole Python file. We run it against both possible customer requirements.

## change one digit

```diff
- … recovered / total: 1/1.
+ … recovered / total: 1/2.
```

Compare rows 1 and 3. One digit changes in the first prompt. In the other two rows we change the text. Put two conflicting rules in one message, or let a new decision settle the issue while an old message is still missing.

![First move in 48 blocks per row. With 1/1 recovered, the agent always wrote for a clear rule and asked for a conflict. With 1/2 it always retrieved unless the customer gave a final rule, then it wrote.](demo/first-move.svg)

**Having every message and having a decision are different things.** In all 48 conflicts the agent asked the customer, got an answer and wrote working code for both possible rulings.

## just copy the messages

Try that first when the text fits. Copying everything averaged **203 bytes** here. A warning, a count and one quote averaged **244**.

Each row covers 48 blocks × three histories. The first message stands alone, gets a thank-you or gets reversed. “Both” requires correct delivery on both the thank-you and the reversal. We count archive calls and questions once per history, even when two histories share a decision.

| Handoff | Right | Both | Fetch + ask |
| --- | ---: | ---: | ---: |
| First quote | 122/144 | 26/48 | 75 + 3 |
| + warning | 133/144 | 37/48 | 108 + 3 |
| + count | 144/144 | 48/48 | 96 + 0 |
| All quotes | 144/144 | 48/48 | 48 + 2 |

Even with every quote in hand, the agent still checked the archive 48 times and asked twice. Why check? **A complete copy of a one-message history can look exactly like a handoff that lost a correction.** [Compare the two inputs](docs/results.md#what-a-complete-copy-leaves-out).

Wording mattered. With just a warning added, one phrasing got **13/24** pairs right and the other **24/24**. Adding the count got **24/24** with each. [Full results and retries](docs/results.md) · [Plan](docs/enough.md) · [Recording](demo/enough.json)

## one awkward success

In block 5 the archive was offline. The agent took an old request for a CSV byte order mark (BOM) as settled. It asked about the header, columns, delimiter, line endings and quoting.

We'd promised a complete answer to any question. Our scripted customer also told it to drop the BOM. The agent got the file right.

**What if the customer had answered only what the agent asked?** [Read both conversations](docs/results.md#what-did-it-actually-ask).

## hack on it

Start with [the loop and the histories](namo/enough.py) or change [the hand-written policy](tests/test_enough.py). This is one model (`gpt-6.3-astra`), two tiny jobs, repeated prompts and made-up prices. No training or local GPU required.

[Reproduce the run](docs/results.md#reproduce) · [The earlier agent that stopped at a question](docs/ask.md) · [Pack your own session](docs/cli-formats.md) · [Stop and resume](docs/experiment.md#stop-and-resume)

Live runs use the signed-in Codex CLI and consume quota. Live runs, `--verify` and some tests execute Python locally. Review the [isolation notes](docs/experiment.md#execution) first. [MIT](LICENSE)
