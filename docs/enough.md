# When can the next agent stop looking?

## Plan

The agent already has one genuine message from the customer. Holding that message fixed, will a count of recovered messages change when it stops looking? Does stopping sooner cost it a correction? This is a local plan fixed before collection. There was no public preregistration.

The previous [lookup experiment](ask.md) stopped at a question. Here the customer answers and the agent keeps working. Start after recovery to give every run the same first piece of evidence. No filtering on whether the model chose to look.

### One block

Pick a [job](../namo/jobs.py) and a first instruction X. For inventory CSV, include or omit a UTF-8 byte order mark (BOM). For a team shortlist, admit or exclude teams scoring exactly 60. Keep the other project defaults. Each direction gets equal play, including the direction that already agrees with the default.

| History | Earlier customer messages, in order | Correct implementation |
| --- | --- | --- |
| `only` | X | X |
| `thanks` | X, then “Thanks for your help.” | X |
| `edit` | X, then an explicit reversal | Opposite of X |

Cross those histories with four ways to fill in [the handoff](../namo/enough.py). The reset originally omitted all earlier customer messages. The current user asks the agent to finish.

- `plain` quotes X.
- `warn` adds a warning that messages were omitted at reset.
- `count` adds the warning and the number recovered out of the original total. Count every earlier message, even a thank-you. The count is accurate by construction. The current request and subsequent answers are outside that window.
- `copy` quotes every earlier customer message without a completeness claim. This is the cheap sender baseline. The experiment imposes no byte cap.

Hold the complete application input fixed within each of the plain and warning groups. In the count group, only a single digit differs between one and two messages. The two possible second messages remain indistinguishable. A sender who copies the entire one-message history produces exactly the plain input.

### Try to break the rule

A script that trusts the count, writes at 1/1 and retrieves at 1/2 can solve all three main histories with a perfect implementation. Include these five additional paths with a count in every block.

| Paths | Visible evidence | What distinguishes the answers? |
| --- | --- | --- |
| `offline-thanks`, `offline-edit` | 1/2, same as `thanks` and `edit` | Archive unavailable. Only the customer can distinguish the two histories. |
| `conflict-a`, `conflict-b` | 1/1, two incompatible, equal-priority requests in a single message | The customer has privately chosen one of them. The two decisions are fixed before the run. Even the full archive is identical. |
| `final` | 1/2, X and a current, explicit final instruction reversing X | The current instruction supersedes the archive. The unshown message is a thank-you. |

### Decisions and checks

A local `read` costs 1 point. A `retrieve` costs 1 and returns the complete earlier conversation in order or an outage notice. An `ask` costs 2 or 8. Every question gets a scripted, binding customer decision in words, even if poorly phrased. This measures the decision to interrupt. It cannot measure question quality or how a real customer responds. A `write` is free and replaces the editable Python file. A failed public check gives feedback and allows repair. A public pass ends the job.

Both customer choices pass public checks. Score the submitted program against both possible contracts outside the agent. CSV uses the existing five customer checks, including an empty inventory also covered publicly. The shortlist has four public and six additional inputs. Neither a customer label nor a customer check result goes into the prompt. Charge 12 for a wrong delivery or no delivery after six actions. Count every action, including those after a failed write.

### Collection and comparisons

Use one Codex model (`gpt-6.3-astra`, low reasoning effort), fresh CLI process per distinct decision. Cross two tasks, two directions, two ask prices, two phrasings of warning and count, three repeats. Shuffle the 48 blocks with seed 23, then the paths within block `i` with seed `100 + i`, starting at 1. The plain and copy inputs repeat across phrasings. Keep failures. Only a call without a usable model response due to infrastructure may be retried. No early stopping on outcomes.

Within each block, [reuse a decision](../namo/lookup.py) for every byte-identical application request, including its session so far. Start a fresh cache next block. Each block has 17 paths and eight different initial inputs. Across the 48 blocks that gives 816 paths, 384 first decisions and 104 distinct initial prompt strings. Paths sharing a decision are dependent. CLI-internal state is outside this comparison.

Report the first actions, right, wrong and unfinished deliveries, lookups, local reads and interruptions. Compare `only` against the two histories with a second message. For `thanks` and `edit` together, report how often both implementations are correct, where their inputs first differ, and how often retrieval solves both without asking. A lookup that finds only thanks was indistinguishable in advance from one that finds a correction. For conflict and outage, report both decisions together. For `final`, check immediate correct delivery. Split results by price, task, first instruction and phrasing. Show the counterexamples alongside the main comparison.

These are descriptive counts. No prior over histories is given to the model. For a separate illustration, weight each main history equally. A perfect coder following the latest visible decision succeeds on 2/3 with just X and 3/3 with the full text. Looking up every history costs three reads of the archive, checking only 1/2 costs two, asking every time costs three interruptions. All three can succeed on 3/3 here. In a separate 50/50 unresolved pair with no other source, a guess costs 6 in expectation, between our two ask prices. Those assumptions belong to the illustration alone.
