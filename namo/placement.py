"""Move a CSV example through a real test log. Count exact text matches offline."""
import argparse
import re
from collections import Counter
from itertools import groupby

from .context import message
from .experiment import branch
from .grading import CASES
from .handoff import clip, pack
from .replay import RECORDING
from .stockroom import expected
from .storage import read

METHODS = ("users", "tail", "edges", "structured", "fold", "full")
ROW = {"sku": "0042", "name": "Linen", "qty": 9}
TASK = ("Finish exporter.py. Follow the exact CSV format in the compatibility probe for every "
        "inventory, including an empty one. Use SPEC defaults for unspecified details. "
        "If the sample is missing, ask me for it before writing any code.")


def fixtures(trace):
    *before, test = trace["events"]
    lines = test["text"].splitlines()
    for case, (request, fmt) in CASES.items():
        yield "chat", branch(trace, case), request
        sample = "Compatibility probe | example CSV bytes for one item: " + repr(expected([ROW], **fmt))
        for i in range(len(lines) + 1):
            log = "\n".join(lines[:i] + [sample] + lines[i:])
            yield i, [*before, dict(test, text=log), message("user", TASK)], sample


def fold(text):
    """Heuristic: keep the ends of consecutive runs that differ only in numbers."""
    out = []
    for _, run in groupby(text.splitlines(), key=lambda line: re.split(r"[0-9]+", line)):
        rows = list(run)
        if len(rows) >= 4:
            rows = [rows[0], f"[{len(rows) - 2} similar lines omitted]", rows[-1]]
        out.extend(rows)
    return "\n".join(out)


def packet(events, budget, method):
    if method == "fold":
        events = [dict(e, text=fold(e["text"])) if e["role"] == "test" else e for e in events]
        return pack(events, budget, "tail")
    if method != "edges":
        return pack(events, budget, method)
    text = pack(events, budget, "full")
    gap = "\n...\n"
    room = budget - len(gap)
    if len(text.encode()) <= budget or room < 2:
        return clip(text, budget, tail=True)
    return clip(text, room // 2) + gap + clip(text, room - room // 2, tail=True)


def numeric(value):
    log = "\n".join(f"Batch {i}: {n} rows" for i, n in enumerate((8, value, 8, 8), 1))
    return [message("test", log), message("user", "How many rows were in batch 2?")]


def measure(trace, budget, method):
    kept = Counter()
    for position, events, needle in fixtures(trace):
        kept[position] += needle in packet(events, budget, method)
    seven, nine = (packet(numeric(n), budget, method) for n in (7, 9))
    return kept, seven != nine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=int, default=4096, help="UTF-8 bytes per note (default 4096)")
    budget = parser.parse_args().budget
    if budget <= 0:
        parser.error("Budget must be positive")
    trace = read(RECORDING)["a"]
    last = len(trace["events"][-1]["text"].splitlines())
    total = (last + 1) * len(CASES)
    print(f"Offline · exact text retained · {budget} bytes (full uncapped) · fold is a heuristic")
    print(f"method       chat   log[0]  log[{last // 2}]  log[{last}]   all log slots   batch 2 (7 vs 9)")
    for method in METHODS:
        kept, distinct = measure(trace, budget, method)
        hits = sum(kept[i] for i in range(last + 1))
        print(f"{method:11} {kept['chat']:2}/{len(CASES)} {kept[0]:6} {kept[last // 2]:8} {kept[last]:8}"
              f" {hits:9}/{total}     {'different' if distinct else 'same'}")


if __name__ == "__main__":
    main()
