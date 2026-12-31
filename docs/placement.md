# Which line can you afford to drop?

Copy every user message and you keep all twelve requests in the paired exercise. What if the user says “match the example” and the example lives in a tool result?

```sh
python3 -m namo.placement
python3 -m namo.placement --budget 512
```

This [90-line exercise](../namo/placement.py) runs offline. It reads A's events from [the recording](../demo/run.json) and builds two sets of notes in memory.

* **Chat** uses the original [twelve requests](../namo/grading.py). A hit means the whole request appears verbatim in the note.
* **Log** replaces the request with a fixed instruction to match a CSV example. We generate one line of example bytes for each format and insert it before, between or after the 49 lines of A's test output. A hit means the entire example line survives.

Within each format, only the insertion point changes. The log has 50 slots, numbered 0 through 49. Six requests share the default format, so there are seven distinct examples across the 600 placements.

Compare positions **within Log** to isolate the effect of moving a line. Chat uses different wording and lengths. Even a miss can leave useful fragments. No model or generated code runs.

| Method at 4,096 bytes | Chat | Log | What goes into the note |
| --- | ---: | ---: | --- |
| `users` | 12/12 | 0/600 | User messages only, keeping the end if needed |
| `tail` | 0/12 | 445/600 | The end of the transcript |
| `edges` | 12/12 | 396/600 | Half the remaining bytes at each end after a five-byte gap marker |
| `structured` | 12/12 | 12/600 | Requests, changed paths and the last line of each check |
| `fold` | 12/12 | 600/600 | The tail after folding runs of similar test lines |
| `full` | 12/12 | 600/600 | The entire transcript, uncapped |

Try predicting the three `log[i]` columns before you run it. At 4 KiB, slot 24 falls in the gap left by `edges`. Slot 49 makes the example the last line, the only one `structured` copies from this log.

## Break the winner

`fold` treats four or more consecutive lines with the same text around the numbers as a run. It keeps the first and last lines and counts the rest. The CSV example stands out in a wall of passing checks. Can the same heuristic answer “How many rows were in batch 2?”

```diff
 Batch 1: 8 rows
-Batch 2: 7 rows
+Batch 2: 9 rows
 Batch 3: 8 rows
 Batch 4: 8 rows
```

Both versions fit easily. Both fold to the same three lines.

```text
Batch 1: 8 rows
[2 similar lines omitted]
Batch 4: 8 rows
```

The last column compares the two notes byte for byte. With `same`, a reader who gets only the note has no way to tell which answer is right. With `different`, the reader still has to use the evidence.

Try changing `fold` to group only identical lines. Which column gets better? Which gets worse?
