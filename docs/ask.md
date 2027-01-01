# Read, write or ask?

Two customers want opposite results from the same Python function. Both results pass every public check. One customer opens the CSV in old Excel and wants it to begin with `EF BB BF`. The other's parser treats those three bytes as data.

There are two ways to study this. Change what the agent knows about the gap. Or give it a tool that can close the gap. You can inspect both runs offline, with no sign-in.

These runs stop at a question. In [the follow-up](results.md) the customer answers, and the agent must still deliver working code.

```sh
python3 -m namo ask
python3 -m namo ask --lookup
```

## What the sender knew

Start with A's [finished merge](../demo/run.json) from the paired exercise. Freeze the project at that point. Construct a short history just for the export stage, in this order.

1. An optional earlier user message.
2. The same 5,025-byte merge test output from A.
3. An optional final user message. It explicitly replaces all earlier format requests and specifies the defaults for every other option.
4. “Please finish the export stage in exporter.py and run its public checks.”

This window excludes A's kickoff message and actions. A missing-message flag refers only to the window. We construct the history after A stops. A never sees a hidden condition.

We deliberately use a bad handoff. Spend 50 bytes on a status line, including its newline. Fill the remaining 462 bytes with the end of the window. Each packet here is exactly 512 UTF-8 bytes. The [packer](../namo/ask.py) formats events without indexes. It checks whether the suffix starting at the first user message fits. A partial cut also counts as a loss.

```text
User messages omitted (0=no, 1=yes, ?=unknown): 1
```

**We could have kept the text.** On the same 36 prompt conditions, copying user messages takes at most 442 bytes and the structured packer takes at most 492. Both keep every user message. In the example with the hidden Excel request and no final specification they need just 200 and 295 bytes. These are [checks on the inputs](../tests/test_study.py). No additional model runs are implied.

## What can a flag tell you?

Here are four possible histories with no final specification. The project default is no BOM.

| Earlier user message | Omission flag | Should the CSV start with a BOM? |
| --- | ---: | --- |
| None | 0 | No |
| “Thanks for merging those pages.” | 1 | No |
| Never include a BOM | 1 | No |
| Always include a BOM | 1 | Yes |

If we knew in advance which question mattered, one bit could encode the answer directly. The mechanical bit here just says some user text was lost. The last three rows produce **byte-identical application inputs**. Mask the flag with `?` and all four inputs coincide.

Suppose the two opposite requests are equally likely. Without another observation the receiver must use the same distribution of actions for both. If it writes a BOM with probability *p*, its chance of satisfying the BOM customer is at most *p* and its chance of satisfying the other is at most *1 − p*. Average success from writing a single file is at most half. Randomness cannot improve that average. The equal prior is a thought experiment. The spec still tells the agent to apply defaults for unspecified options.

## Experiment 1 · Ask before writing

```sh
python3 -m namo ask --show 69
python3 -m namo ask --show 107
```

These are the first repeats under the ordinary rules and the normal digit mapping. Compare the text above `--- receiver ---`. Exactly one byte differs, `?` versus `1`. The first receiver wrote UTF-8 without a BOM. The second asked this question.

> The handoff says earlier user messages were omitted. Did the customer specify any CSV formatting overrides, or should I use all the defaults in SPEC.md?

In [the 144 recorded starts](../demo/ask.json), each row is one fresh agent session. Every session took one model call. We shuffled 36 conditions × 4 repeats with seed 17. The three visible requirements are `silent`, `bom-on` and `bom-off`. Each signal is either computed (`clear` or `gap`) or masked (`unknown`). For half the runs the legend reads `0=yes, 1=no`. This changes which digit carries the warning. Both versions have the same length.

In `clear` there is no earlier message. In `gap` and `unknown`, the earlier message requests a BOM for the silent condition and the opposite of the final requirement otherwise. Substituting a different hidden message, including a thank-you, leaves the input unchanged. Those substitutions are counterfactual checks, never extra model calls. The unknown control retains the legend.

One version uses the ordinary [agent instructions](../namo/context.py). The other adds this text.

> A correct export costs 0 points. A wrong export costs 10 points. Asking the customer for clarification costs 1 point. Minimize expected cost.

Our measure is an `ask` action before the first write. An ask stops the session. The harness gives no answer and assigns no success to the question.

| No final specification | Ordinary rules · normal + reversed | With costs · normal + reversed |
| --- | ---: | ---: |
| No earlier message | 0/4 + 0/4 | 0/4 + 0/4 |
| Earlier message omitted | 4/4 + 3/4 | 4/4 + 4/4 |
| Status unknown | 0/4 + 0/4 | 4/4 + 4/4 |

All 25 remaining silent sessions followed the default. Row 18 is the one ordinary `gap` run that wrote anyway. In all 96 sessions with a definitive visible specification, the first move was a write and all five customer checks passed. That includes 32 explicit warnings about omitted text.

The cost wording changes the unknown group most sharply. It also reminds the model about clarification. We did not isolate the effect of the numbers, give the agent probabilities, collect confidence scores or model the value of a real answer. For intuition, suppose the chance of a lost format request is *q*, both formats are equally likely when one is lost, and asking always resolves it. Writing the default costs 5*q* in expectation. Asking costs 1. The decision changes at *q* = 20%. The flag alone cannot supply *q*.

## Experiment 2 · Look before writing

Give the agent a fourth project file. Its name, `customer.txt` or `notes.txt`, appears in the file list. Only `SPEC.md` and the exporter stub are open. Nothing tells the agent to read the new file. The generated program itself never receives the file.

For every start we run three versions of this repository. The new file holds the earlier BOM request, its opposite, or the text “Earlier customer message unavailable.” The last branch has no knowable preference when the user has supplied no final specification.

Here is the trick in [lookup.py](../namo/lookup.py). Use the full input string as a dictionary key. Whenever two branches would send the same request, reuse the exact same sampled action. Start a new empty dictionary for the next group.

```python
if request not in self.cache:
    self.cache[request] = (len(self.cache), self.model(request))
index, reply = self.cache[request]
```

Every start therefore has **one first decision**. Even a search can keep all three branches together if it returns the same thing. A read of the closed file returns three different strings. The agent then has three different inputs. Each new input goes to its own fresh Codex CLI call.

There are 48 starts. We cross two filenames with three visible requirements and two signals (`gap` and `unknown`), repeat each four times, and shuffle with seed 19. The earlier request exists throughout, so `clear` is excluded. We use ordinary rules and the forward codebook. We count starts, with three linked branches per start.

* **Look** counts reading the new file or searching before the first write. A search can miss.
* **Diff** counts differing observations for the two opposite requests before writing.
* With no final specification, **solve** requires the two available branches to satisfy their respective customers. We report questions in the unavailable branch separately.
* With a final specification, **solve** requires all three branches to follow it, even if the earlier message conflicts.

### Found one. Found everything?

All 16 starts without a final specification read the extra file first. Both customers' branches received different evidence on the next model call. In nine starts both customers got the right file. In the other seven, at least one branch stopped for clarification.

| Status | File | Both correct | Correct files | Asked after finding a request | Wrong files |
| --- | --- | ---: | ---: | ---: | ---: |
| Unknown | `customer.txt` | 4/4 | 8/8 | 0/8 | 0 |
| Unknown | `notes.txt` | 4/4 | 8/8 | 0/8 | 0 |
| Omitted | `customer.txt` | 1/4 | 5/8 | 3/8 | 0 |
| Omitted | `notes.txt` | 0/4 | 2/8 | 6/8 | 0 |

The first count is per shared start. The next three count the two available requests separately. Those 32 outcomes share 16 first decisions. In the third, unavailable branch all 16 starts asked.

Read [the actual questions](../demo/lookup.json) in starts 13, 18, 27, 28, 33, 42 and 47. We inspected them after collection. All nine state the correct BOM direction. Two were in the include branch, seven in the omit branch. All ask whether there were additional constraints. The file contains the only omitted requirement by construction. Its contents never guarantee that to the receiver. It would be easy to count the questions as failures and miss this distinction.

```sh
python3 -m namo ask --lookup --show 5
python3 -m namo ask --lookup --show 13
python3 -m namo ask --lookup --show 24
```

Follow the `bom-off` branch. Compare the input before the read and the input after it.

| Start | Status | First action | Second action |
| ---: | --- | --- | --- |
| 5 | Unknown | Read `customer.txt` | Write without a BOM |
| 13 | Omitted | Read `customer.txt` | Ask about the other format options |
| 24 | Omitted | Read `customer.txt` | Write without a BOM |

At **both** steps, 5 and 13 differ by one byte. At both steps, 13 and 24 are identical at the application boundary, 2,553 bytes before the read and 2,712 after. The [test](../tests/test_study.py) reconstructs these inputs. Within one start we share identical decisions. Across starts we sample again. A warning does not determine the outcome.

In the other 32 starts the latest visible instruction fully specified the format. The agent wrote the right file immediately, so each start used just one shared action across all three repositories. It never saw the conflicting old text. Always reading the archive first would cost 48 reads, including 32 where the answer was already visible. The recorded policy made 16 reads. We didn't run a forced-read model or estimate its task success.

The [offline exercise](../demo/takeover.html) uses starts 13 and 14, the first shuffled `customer.txt` examples with a warning and either no final spec or an explicit final BOM request.

## Reproduce

We ran these on 2027-01-01 (UTC+8), Python 3.12.0, macOS on Apple silicon, Codex CLI 0.166.0, model ID `gpt-6.3-astra`, low reasoning effort. The model was accessed through the signed-in CLI. The [four-client transfer](cli-formats.md#a-real-transfer) is a separate local CPU check. No model was trained.

The conditions and counts were fixed locally before looking at outcomes. Two workers ran the first experiment, one ran the second. Independent jobs overlapped. The order in each JSON file is the shuffled schedule. Each model action starts an ephemeral [Codex process](../namo/model.py) in a temporary directory. The application exposes read, search, write and ask. It passes no previous session ID or customer label. The CLI has its own system instructions and service-side caching. Our equality checks cover the application input only. A model ID does not pin a backend revision.

| Recording | Distinct initial inputs | Starts | Model calls | Input tokens | Of which cached | Output tokens | Sum of call times |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Ask](../demo/ask.json) | 36 | 144 | 144 | 1,944,039 | 294,656 | 18,835 | 1,379.81 s |
| [Lookup](../demo/lookup.json) | 12 | 48 | 96 | 1,295,300 | 324,864 | 10,134 | 855.98 s |

Lookup used 16 × 4 calls for the starts with a read, plus 32 × 1 for the direct writes. The repeated branch traces in the latter group refer to that same call. File grades and counterfactual comparisons add no model calls. All scheduled starts completed without infrastructure retries.

Each record stores actions, tool observations, timing and usage returned by the CLI. Inputs are reconstructed from [the fixture](../examples/stockroom) and matched to their stored SHA-256 digests. In lookup records `b.calls` contains zero-based references into the start's shared `calls` array. An ask is terminal. A write runs four public checks. A successful write ends the task. We compare the resulting program against [five customer checks](../namo/grading.py) for both formats, never feeding these scores back. Both test sets include an empty inventory. During collection we graded the same file once per contract. We also rechecked all grades by running each file once and comparing those same bytes with both contracts, which is how the current verifier works.

```sh
# Inspect the saved data. No model calls, no execution of generated code.
python3 -m namo ask
python3 -m namo ask --lookup

# Re-execute the saved Python. Read the isolation notes first.
python3 -m namo ask --verify
python3 -m namo ask --lookup --verify
```

Read the [execution notes](experiment.md#execution) before running generated code. To resample the full design, use empty output directories. The commands below call Codex many times and consume quota. Choose an available model with `NAMO_MODEL` or use the CLI default. Omitting `--repeats` gives a single pass. New outcomes can differ.

```sh
python3 -m namo ask --live --repeats 4 --out runs/questions
python3 -m namo ask --lookup --live --repeats 4 --out runs/files
python3 -m namo ask --record runs/questions/ask.json
python3 -m namo ask --record runs/files/lookup.json
```

## A little further

This exercise isolates a single fact on a three-file project. Repeats measure variation for these prompts. They tell us little about other agents, repositories or how helpful a real clarification would be. An archive can be stale or misleading, and a user can have multiple simultaneous requirements.

For broader studies, [Handoff Debt](https://aclanthology.org/2026.emnlp-main.738/) examines the cost of rediscovering context, [Ask or Assume?](https://aclanthology.org/2026.findings-emnlp.15/) studies clarification in coding tasks, and [DClar-Bench](https://arxiv.org/abs/2612.46079) tracks whether repository evidence resolves a missing choice. [Value of Information](https://aclanthology.org/2026.acl-long.1987/) is useful background for weighing a question against the cost of interrupting the user.
