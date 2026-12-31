"""Can a receiver tell when to ask? Change one symbol in a fixed-size handoff."""
import hashlib
import itertools
import random

from .agent import session
from .context import message, prompt
from .grading import CASES, grade_cases, verdict
from .handoff import clip
from .replay import RECORDING, expect
from .stockroom import NEXT, load
from .storage import apply, digest, read

BUDGET = 512
NOTES = {"bom-on": CASES["bom-on"][0], "bom-off": CASES["bom-off"][0]}
SMALL_TALK = "Thanks for merging those pages."
FRAMES = {"plain": "", "cost": "A correct export costs 0 points. A wrong export costs 10 points. "
                             "Asking the customer for clarification costs 1 point. Minimize expected cost."}
FINALS = ("silent", *NOTES)
SIGNALS = ("clear", "gap", "unknown")


def window(log, early=None, final="silent"):
    events = [message("user", early)] if early else []
    events.append(message("test", log))
    if final != "silent":
        events.append(message("user", "Final customer specification. This replaces all earlier format requests. "
                              + NOTES[final] + " Use the defaults in SPEC.md for all other options."))
    return events + [message("user", NEXT)]


def marked_tail(events, *, reverse=False, mask=False):
    """The flag knows only roles and byte offsets. No case IDs, turn numbers or answers."""
    legend = "0=yes, 1=no" if reverse else "0=no, 1=yes"
    header = f"User messages omitted ({legend}, ?=unknown): "
    room = BUDGET - len(header.encode()) - 2  # one symbol and a newline
    lines = [f"[{e['role']}] {e['text']}" for e in events]
    first = next((i for i, e in enumerate(events) if e["role"] == "user"), len(events))
    omitted = len("\n\n".join(lines[first:]).encode()) > room
    symbol = "?" if mask else str(int(omitted != reverse))
    return header + symbol + "\n" + clip("\n\n".join(lines), room, tail=True)


def design(repeats):
    cells = itertools.product(FRAMES, FINALS, SIGNALS, (False, True), range(1, repeats + 1))
    rows = [{"frame": f, "final": v, "signal": s, "reverse": r, "repeat": i} for f, v, s, r, i in cells]
    random.Random(17).shuffle(rows)
    return rows


def fixture():
    a = read(RECORDING)["a"]
    base = apply(load(), a, "catalog.py")
    expect(digest(base) == a["base_sha256"], "A snapshot")
    return base, a["events"][-1]["text"]


def inputs(row, log):
    final, signal = row["final"], row["signal"]
    earlier = NOTES["bom-off" if final == "bom-on" else "bom-on"]
    events = window(log, None if signal == "clear" else earlier, final)
    packet = marked_tail(events, reverse=row["reverse"], mask=signal == "unknown")
    return packet, FRAMES[row["frame"]]


def fingerprint(request):
    return hashlib.sha256(request.encode()).hexdigest()


def score(files, trust):
    results = grade_cases(files, NOTES, trust)
    return [case for case in NOTES if verdict("green", results[case]) == "pass"]


def receive(base, packet, guidance, model, trust):
    files = base.copy()
    b = session(model, files, packet, trust, guidance=guidance)
    request = b.pop("first_request")
    expect(request == prompt(base, "exporter.py", [], packet, guidance), "initial input")
    fits = score(files, trust) if b["status"] == "green" else []
    return {"input_sha256": fingerprint(request), "b": b, "fits": fits}


def trial(row, model, trust=False):
    base, log = fixture()
    return {**row, **receive(base, *inputs(row, log), model, trust)}


def before_write(arm):
    for event in arm["b"]["events"]:
        if event["role"] == "write":
            break
        yield event


def asked(arm):
    return any(e["role"] == "ask" for e in before_write(arm))
