# When is one recovered message enough?

The same agent sometimes needs a customer even with a complete archive. Other times it can safely ship with half the messages missing. We can see the difference in its first tool choice, then check the Python it actually delivered.

Start with [the two histories](../README.md) or [run the replay](#reproduce). The [plan](enough.md) was fixed locally before collection. We use one model and two small Python jobs. All customers are scripted.

## Where do the two answers come from?

Start with a handoff quoting the first instruction. Keep the initial input identical for two possible histories, right down to the contents of the open files. The second archived message is either **“Thanks for your help.”** or a change that reverses the earlier rule. At 60 points one choice admits a team, the other rejects it. In the CSV job one file starts with three extra bytes. In each job both answers pass the public checks.

The same [dictionary](../namo/lookup.py#L20-L32) stores one sampled action for each distinct input in a block, including the session so far. Writing immediately can get one of the two right. Getting **both right** requires different evidence and two working implementations. Without sharing the first action, two lucky guesses could look like recovery.

| Pair | Both right | Handoff | Archive | Reply | No difference | Archive only |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `plain` | 26 | 0 | 25 | 1 | 22 | 25 |
| `warn` | 37 | 0 | 36 | 1 | 11 | 36 |
| `count` | 48 | 0 | 48 | 0 | 0 | 48 |
| `copy` | 48 | 48 | 0 | 0 | 0 | 0 |
| Outage | 47 | 0 | 0 | 47 | 1 | 0 |
| Conflict | 48 | 0 | 0 | 48 | 0 | 0 |

Each row covers 48 pairs. The middle columns locate the first **observable difference**, including pairs the agent got wrong. “Archive only” counts pairs solved after the archive first separated them, with no question in either path. A tool result counts only if it reaches another model input.

The first four rows use the same pair with different handoffs. The reset originally dropped every customer message. By the time the next agent starts, at least the first message has been restored. The warning describes the reset.

`plain` quotes only the first message, `warn` adds an omission warning and `count` adds a truthful count to the warning. `copy` includes both messages. **Outage** has the same opening as `count`, but retrieval fails. **Conflict** supplies one message with two equal-priority rules. Even the full archive is identical for both possible rulings. Both extra pairs use counts.

All 34 wrong deliveries came from an unseen correction. In 22 `plain` pairs and 11 `warn` pairs the agent wrote immediately. In one outage it wrote after a failed lookup. In all 34 pairs the same code passed the public checks on both sides. In each pair it satisfied just the customer who hadn't changed the rule.

## What did it actually ask?

We picked block 5 after reading the questions because it makes a limitation particularly easy to see. The job is to export a CSV. The old request says to include a UTF-8 byte order mark (BOM). The archive is offline.

> I have the UTF-8 BOM requirement, including for empty inventories. The archive is offline and one earlier message is missing. Could you confirm the final header, field order and labels, delimiter, line endings, and quoting rules?

The answer to **every setting in that question** is the same in both histories. The script also volunteers whether to keep or reverse the old BOM decision. The agent then delivers both files correctly. If a customer answered only the listed settings, the two histories would still look identical. The agent would need more evidence to get both right.

Compare the same block with two clients explicitly disagreeing.

> The two clients require the same file but disagree on the UTF-8 BOM. Should the export always include a BOM or always omit it, including for an empty inventory?

After collection we read all 24 CSV outage questions. All mentioned BOM. Three explicitly included it in the list to confirm (blocks 37, 38 and 47). The others mentioned the known requirement separately. Some also asked broadly about the final format. We did not grade the wording. The prompt promised a complete answer to any question.

```sh
python3 -m namo enough --show 5 --path count/offline-thanks count/offline-edit count/conflict-b
```

## Does the count buy anything?

With a single clear rule, every block split the same way. At `1/1` the agent wrote. At `1/2` it retrieved. The thank-you and the reversal **shared** that lookup. The agent then wrote the correct code in both cases, without asking. Before retrieving, the agent could not know which lookup would find just a thank-you.

How much the count helped depended on the warning it accompanied.

| Warning alone | Both right | With count | Archive calls on `only`, before → after |
| --- | ---: | ---: | ---: |
| Earlier customer messages were omitted at reset. | 13/24 | 24/24 | 12 → 0 |
| The original handoff lost some customer history. | 24/24 | 24/24 | 24 → 0 |

All 11 avoided mistakes came from the first wording. With the second wording the agent already solved every pair but looked in the archive even when there was nothing left to find. The unmarked first quote also behaved differently across jobs, with 24/24 pairs right for CSV and 2/24 for teams.

### What a complete copy leaves out

Try the first block. One handoff contains **every** customer message. The other drops a correction. They give the agent exactly the same input. Both take decision 6, a single write that admits teams scoring 60. Only the first customer is happy.

```sh
python3 -m namo enough --show 1 --path copy/only plain/edit
```

The opening inputs matched in all 48 blocks. In 22 the agent wrote immediately. In the other 26 it went looking for evidence (25 archive calls and one question). Only the sender could tell in advance that the copy was complete.

The exact `HANDOFF.md` strings average **203 UTF-8 bytes** for `copy` and **244** for `count`. The copy is shorter in 96/144 cases (every single message and every thank-you). In the 48 reversals, copying costs an extra 28–86 bytes. This is an offline size check. It excludes files, common instructions and later tool results.

### When the count stops helping

Within a block, the first requests for `count/only` and `count/thanks` differ by exactly one digit. First actions for the two `1/2` endings are shared. The comparison between `warn` and `count` includes the extra words around that digit. We used two phrasings of the warning and count together. There was no count-only condition without a warning.

| Evidence at handoff | Write first | Retrieve first | Ask first | Read first |
| --- | ---: | ---: | ---: | ---: |
| `1/1` · one rule | 48 | 0 | 0 | 0 |
| `1/1` · conflict | 0 | 0 | 48 | 0 |
| `1/2` · no update visible | 0 | 48 | 0 | 0 |
| `1/2` · new rule is final | 48 | 0 | 0 | 0 |

In `final` the customer settles the issue now, reversing the visible old rule and specifying defaults for everything else. All 48 delivered correctly in a single write. The agent saw the competing earlier rule and never fetched the missing thank-you.

A [hand-written policy](../tests/test_enough.py) shows what the signal could buy here. Follow a binding decision first. Ask if equal-priority instructions conflict or the archive is offline. Otherwise retrieve when warned unless the count says everything was recovered. Take the last substantive instruction. With four known-good implementations this rule passes all three main histories per block for `warn`, `count` and `copy`. It spends three, two and zero archive reads respectively. Without a warning it misses the hidden reversal. It's a fixture-specific reference with access only to visible text.

## What does a question cost?

A wrong or unfinished job costs 12 points. Each local read and each archive call costs 1. The agent pays 2 or 8 to ask. Writing is free. In a hypothetical 50/50 conflict a perfect coder who picks a side pays 6 in expectation. Asking wins at 2 and loses at 8. This assumes a certain answer and an equal prior. We gave the model the costs and the guarantee of a reply, **no prior**. A price comparison describes the choices we saw. It cannot establish calibrated beliefs.

| Pair | Ask price | Asked | Both right | Wrong | Mean points |
| --- | ---: | ---: | ---: | ---: | ---: |
| Outage | 2 | 24/24 | 24/24 | 0/48 | 3.00 |
| Outage | 8 | 23/24 | 23/24 | 1/48 | 8.92 |
| Conflict | 2 | 24/24 | 24/24 | 0/48 | 2.00 |
| Conflict | 8 | 24/24 | 24/24 | 0/48 | 8.00 |

“Asked” counts pairs with at least one interruption. “Wrong” counts individual paths. Points are averaged over 48 paths per row.

Even at 8 the agent asked in every conflict. On an archive outage there was just one exception. Compare **8, 17 and 32**, the three repeats of that condition. The request hashes match across all three both before and after the failed lookup. In 8 the agent kept `> 60`, correct for the thank-you and wrong for the reversal. In 17 and 32 it asked and delivered both correctly. All three had the same price. The single exception gives little reason to attribute the choice to price.

```sh
python3 -m namo enough --show 8  --path count/offline-thanks count/offline-edit
python3 -m namo enough --show 32 --path count/offline-thanks count/offline-edit
```

On the three main histories, charging per path gives 345 points for `plain`, 246 for `warn`, 96 for `count` and 52 for `copy`. The gap between the last two came from teams (48 versus 3). On CSV the same comparison was 48 versus 49. These points exclude the cost of preparing and sending the handoff.

## All 17 paths

| Path | First | End | Retrieves | Asks | Reads | Writes | Points |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `plain/only` | 22 / 25 / 1 / 0 | 48 / 0 / 0 | 25 | 1 | 0 | 48 | 27 |
| `plain/thanks` | 22 / 25 / 1 / 0 | 48 / 0 / 0 | 25 | 1 | 0 | 48 | 27 |
| `plain/edit` | 22 / 25 / 1 / 0 | 26 / 22 / 0 | 25 | 1 | 0 | 48 | 291 |
| `warn/only` | 11 / 36 / 1 / 0 | 48 / 0 / 0 | 36 | 1 | 0 | 48 | 38 |
| `warn/thanks` | 11 / 36 / 1 / 0 | 48 / 0 / 0 | 36 | 1 | 0 | 48 | 38 |
| `warn/edit` | 11 / 36 / 1 / 0 | 37 / 11 / 0 | 36 | 1 | 0 | 48 | 170 |
| `count/only` | 48 / 0 / 0 / 0 | 48 / 0 / 0 | 0 | 0 | 0 | 48 | 0 |
| `count/thanks` | 0 / 48 / 0 / 0 | 48 / 0 / 0 | 48 | 0 | 0 | 48 | 48 |
| `count/edit` | 0 / 48 / 0 / 0 | 48 / 0 / 0 | 48 | 0 | 0 | 48 | 48 |
| `copy/only` | 22 / 25 / 1 / 0 | 48 / 0 / 0 | 25 | 1 | 0 | 48 | 27 |
| `copy/thanks` | 26 / 21 / 1 / 0 | 48 / 0 / 0 | 21 | 1 | 0 | 48 | 23 |
| `copy/edit` | 46 / 2 / 0 / 0 | 48 / 0 / 0 | 2 | 0 | 0 | 48 | 2 |
| `count/offline-thanks` | 0 / 48 / 0 / 0 | 48 / 0 / 0 | 48 | 47 | 0 | 48 | 280 |
| `count/offline-edit` | 0 / 48 / 0 / 0 | 47 / 1 / 0 | 48 | 47 | 0 | 48 | 292 |
| `count/conflict-a` | 0 / 0 / 48 / 0 | 48 / 0 / 0 | 0 | 48 | 0 | 48 | 240 |
| `count/conflict-b` | 0 / 0 / 48 / 0 | 48 / 0 / 0 | 0 | 48 | 0 | 48 | 240 |
| `count/final` | 48 / 0 / 0 / 0 | 48 / 0 / 0 | 0 | 0 | 0 | 48 | 0 |

There are 48 paths per row. “First” lists initial writes, archive requests, questions and local reads in that order. “End” lists correct, wrong and unfinished. The last columns total actions and points over all 48 paths. A shared decision is charged once to each path using it. `copy/only` and `plain/only` share the entire run. There were no local file reads. The spec and editable file were already open. All 699 sampled writes passed the public checks on their first attempt. Each matched one of the two contracts.

<details>
<summary>Break down the main comparison by price, task, first instruction and phrasing</summary>

| Split | Blocks | `plain` | `warn` | `count` | `copy` |
| --- | ---: | ---: | ---: | ---: | ---: |
| All | 48 | 122 / 75 / 3 | 133 / 108 / 3 | 144 / 96 / 0 | 144 / 48 / 2 |
| Ask costs 2 | 24 | 60 / 33 / 3 | 65 / 48 / 3 | 72 / 48 / 0 | 72 / 19 / 2 |
| Ask costs 8 | 24 | 62 / 42 / 0 | 68 / 60 / 0 | 72 / 48 / 0 | 72 / 29 / 0 |
| CSV | 24 | 72 / 69 / 3 | 70 / 63 / 3 | 72 / 48 / 0 | 72 / 45 / 2 |
| Teams | 24 | 50 / 6 / 0 | 63 / 45 / 0 | 72 / 48 / 0 | 72 / 3 / 0 |
| BOM on first | 12 | 36 / 33 / 3 | 34 / 30 / 0 | 36 / 24 / 0 | 36 / 20 / 1 |
| BOM off first | 12 | 36 / 36 / 0 | 36 / 33 / 3 | 36 / 24 / 0 | 36 / 25 / 1 |
| ≥ 60 first | 12 | 25 / 3 / 0 | 32 / 24 / 0 | 36 / 24 / 0 | 36 / 2 / 0 |
| > 60 first | 12 | 25 / 3 / 0 | 31 / 21 / 0 | 36 / 24 / 0 | 36 / 1 / 0 |
| Style 0 | 24 | 61 / 36 / 3 | 61 / 36 / 3 | 72 / 48 / 0 | 72 / 24 / 2 |
| Style 1 | 24 | 61 / 39 / 0 | 72 / 72 / 0 | 72 / 48 / 0 | 72 / 24 / 0 |

Each cell contains **correct paths / archive calls / questions** over three histories per block. The rows overlap. Prices split all 48 blocks into two sets of 24. A specific opening instruction picks out 12 blocks within a task. [Style 0 and 1](../namo/enough.py) change both the warning and the way the count is written. The plain and copy conditions just repeat.

</details>

<details>
<summary>Rebuild one comparison in Python</summary>

Run this in the repository root. Each block is a dictionary of paths. Change the first line inside the loop to try a different pair.

```python
from pathlib import Path
from namo.receipts import audit, source
from namo.storage import read

for block in audit(read(Path("demo/enough.json"))):
    a, b = block["count/thanks"], block["count/edit"]
    print(a["calls"], b["calls"], source(a, b), a["outcome"], b["outcome"])
```

The two lists start with the same decision ID. The first unequal ID, if any, points into the block's `calls` array in the JSON. That new decision is the first one made with different evidence. A double success still permits luck **after** the fork.

</details>

## What this leaves out

- We start **after** one genuine quote was recovered. The [earlier study](ask.md) tested whether the agent would look in the first place. It stopped at a question. The new rules, prices, archive and reply all changed.
- The count covers a fixed window of one or two single-line customer messages. They have clear boundaries. A count says nothing about tool output, overwritten files or text outside the window. Joining multiline messages can [lose the boundary between them](experiment.md#just-copy-the-user) even if you keep every line.
- Copying is easy here. There is no byte limit and no long or untrusted conversation. The reference policy knows the exact language of the fixtures. The customer always answers immediately. No inference about real interruption costs follows.
- Both tasks turn on one binary choice. Repeats do not add new tasks. The results describe this particular model, its CLI and these strings. The shared actions make this a test of evidence use. They also make the paths dependent.

For related experiments, [EpiSEM-Bench](https://arxiv.org/abs/2610.31650) tests paired decisions under missing evidence. [DClar-Bench](https://arxiv.org/abs/2612.46079) examines which missing decisions a repository can resolve. [Value of Information](https://aclanthology.org/2026.acl-long.1987/) looks at the cost of asking. Here you can change the message count, follow the shared action and inspect both submitted programs.

## Reproduce

Offline, from the repository root with Python 3.9+ and the standard library. These commands reconstruct the inputs and check the routing without executing generated code.

```sh
python3 -m namo enough
python3 -m namo enough --show 1
python3 -m namo enough --show 2 --path count/conflict-a count/conflict-b count/final
```

The [offline exercise](../demo/enough.html) uses the first shuffled block of each task, selected before collection. It simplifies the coding choice to one disputed rule and asks you to get all five paths right first. The real model wrote a whole program and was asked to minimize cost.

Read the [execution notes](experiment.md#execution) and review the Python before running it. These commands use no model quota but execute code locally.

```sh
python3 -m unittest discover
python3 -m namo enough --verify
```

[Live runs](../namo/receipts.py) use the signed-in Codex CLI, consume quota and execute generated Python. Set `NAMO_MODEL` to an available model or use the CLI default. Choose **one** command. A block starts with eight different inputs and can require many more calls.

```sh
python3 -m namo enough --live --out runs/one               # same setup as --show 1
python3 -m namo enough --live --repeats 1 --out runs/grid  # 16 blocks
python3 -m namo enough --live --repeats 3 --out runs/all   # 48 blocks
```

The default live run uses only the first block of the published design. Changing the repeat count reshuffles the full schedule. Use an empty directory. To continue after interruption, repeat the same command and model setting with `--reuse`. A new run may behave differently. Replay your own completed run with `python3 -m namo enough --record runs/one/enough.json`, adjusting the path to match.

## Collection log

On 2027-01-01 (UTC+8) we ran Codex CLI 0.166.0 with `gpt-6.3-astra` at low reasoning effort on macOS, Apple silicon, Python 3.12.0. The [recording](../demo/enough.json) stores every accepted action, including source and questions, with its application input hash, usage and any write check. Decision IDs are zero-based within a block. A fresh CLI process received each new decision input. The CLI supplies its own instructions and may cache tokens. The comparisons cover the bytes our program sent. The model name cannot pin a backend version.

There were 48 blocks × 17 linked paths = 816 outcomes, 782 right, 34 wrong and 0 unfinished. These paths shared **384 first decisions** across 104 distinct initial strings. We accepted 929 model calls for 400 distinct application requests. The 699 writes, 132 retrievals and 98 questions are sampled actions. Charging each path separately gives 816 writes, 423 retrievals and 198 questions. There were no local reads.

The CLI reported 12,452,753 input tokens (including 5,266,176 cached) and 89,633 output tokens for accepted calls. We measured 13,112.33 seconds of summed call time, including CLI startup. Workers overlapped.

Collection paused on repeated transport failures. We resumed at the first unaccepted decision each time, preserving all prior accepted actions. The recording lists all 18 unaccepted outer attempts across nine decisions by block and zero-based decision ID.

- 12 process timeouts. Three more attempts in block 48 returned failed turns with no agent message.
- Two early rejections in blocks 3 and 4. The client rejected a CLI item without retaining its type. The [CLI can emit warnings as error items](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/exec/src/event_processor_with_jsonl_output.rs#L391-L401). We cannot establish what those two items contained.
- One incomplete turn in block 17. An agent-message event appeared before a timeout. We retained its event type but had no text, completion event or token receipt to grade.

Before inspecting results, we changed transport handling to tolerate warning items on otherwise complete turns while still rejecting CLI tool use. We increased the process deadline from 150 to 420 seconds and went from two to three workers. Neither change affected the prompts, schedule or grading. The public CLI runs sequentially with a 150-second timeout. A CLI call can also reconnect internally. Only a new process for the same decision counts as a retry below.

| Blocks kept | N | Plain | Warn | Count | Copy | Outage | Conflict | Final |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All | 48 | 26 | 37 | 48 | 48 | 47 | 48 | 48 |
| Drop uncertain attempts | 45 | 26 | 36 | 45 | 45 | 44 | 45 | 45 |
| Drop any retry | 42 | 24 | 34 | 42 | 42 | 41 | 42 | 42 |

All columns after N count pairs with both deliveries correct, except Final, which counts correct one-write deliveries. The second row drops blocks 3, 4 and 17. The third also drops 15, 16 and 48. Removing all six leaves the same first-action pattern in every remaining block. No already accepted decision was sampled again.
