"""Save each distinct decision once. Rebuild all observations and outcomes on replay."""
import json
import math
import os
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import enough
from .ask import fingerprint
from .jobs import check, job
from .model import Codex
from .replay import RECORDING, expect
from .runner import sandbox
from .storage import read, replace_note


def validate_reply(turn):
    usage = turn["usage"]
    expect(all(type(usage[k]) is int and usage[k] >= 0 for k in ("input", "cached", "output"))
           and usage["cached"] <= usage["input"] and type(usage["seconds"]) in (int, float)
           and 0 <= usage["seconds"] < math.inf, "call usage")
    action = turn["action"]
    expect(isinstance(action, dict) and set(action) == {"tool", "path", "text"}
           and all(isinstance(x, str) for x in action.values())
           and action["tool"] in enough.ACTION["properties"]["tool"]["enum"], "recorded action")


def validate_check(turn, task):
    expect(("check" in turn) == enough.valid_write(turn["action"], task), "write/check")
    if "check" in turn:
        result = turn["check"]
        valid = (set(result) == {"error"} and isinstance(result["error"], str) or
                 set(result) == {"fits"} and result["fits"] in [[], *([k] for k in task.options)])
        expect(valid, "customer checks")


def block(row, *, model=None, saved=None, verify=False, trust=False, pending=None, flush=None):
    """Live and offline share the exact same loop. Plain replay never executes a write."""
    task, calls = job(row["task"]), []

    def decide(request):
        i, digest = len(calls), fingerprint(request)
        if model is None:
            expect(i < len(saved["calls"]), "missing decision")
            turn = saved["calls"][i]
            expect(turn["input_sha256"] == digest, "decision input")
        elif pending is not None and i < len(pending):
            turn = pending[i]
            expect(turn["input_sha256"] == digest, "resume input")
        else:
            action = model(request, enough.ACTION)
            turn = {"input_sha256": digest, "action": action, "usage": model.calls[-1]}
        validate_reply(turn)
        if pending is not None and i == len(pending):
            pending.append(turn)
            flush()  # Save a well-formed answer before running any submitted code.
        if model is not None and "check" not in turn and enough.valid_write(turn["action"], task):
            turn["check"] = check(task, turn["action"]["text"], trust)
        validate_check(turn, task)
        if verify and "check" in turn:
            expect(check(task, turn["action"]["text"], trust) == turn["check"], "executed checks")
        calls.append(turn)
        return turn

    paths = enough.trial(row, decide)
    index = {path["name"]: {k: path[k] for k in ("calls", "wanted", "outcome")} for path in paths}
    record = {"spec": row, "calls": calls, "paths": index}
    if model is None:
        expect(record == saved, "condition, paths or extra decisions")
    if pending is not None:
        expect(len(pending) == len(calls), "resume decisions")
    return record, paths


def schedule(repeats):
    """The small live demo uses the same block as --show 1 in the published run."""
    return enough.design(repeats) if repeats else enough.design(3)[:1]


def audit(record, verify=False, trust=False):
    repeats = record["repeats"]
    blocks = record["blocks"]
    expect(record["study"] == "enough" and type(repeats) is int and repeats >= 0, "study")
    expect("pending" not in record, "unfinished live run, resume with --live --reuse")
    expect(len(blocks) == (16 * repeats if repeats else 1), "study size")
    rows = schedule(repeats)
    for row, saved in zip(rows, blocks):
        _, paths = block(row, saved=saved, verify=verify, trust=trust)
        for path in paths:
            moves = [saved["calls"][i]["action"]["tool"] for i in path["calls"]]
            path["moves"] = moves
            path["cost"] = (moves.count("read") + moves.count("retrieve") + row["price"] * moves.count("ask")
                            + 12 * (path["outcome"] != "right"))
        yield {p["name"]: p for p in paths}


def source(a, b):
    """Which observation first gave the agent different inputs within this block?"""
    if a["initial"] != b["initial"]:
        return "packet"
    if a["calls"] == b["calls"]:
        return "none"  # A tool result at the action limit never reaches another decision.
    for x, y in zip(a["events"], b["events"]):
        if x != y:
            return x["role"]  # retrieve or user reply
    return "none"


def report(blocks):
    print("\nWith a message count             first action per block")
    print("                              write  retrieve   ask  read")
    for label, path in [("1/1  one clear rule", "only"), ("1/1  two conflicting rules", "conflict-a"),
                        ("1/2  no update visible", "thanks"), ("1/2  new rule is final", "final")]:
        moves = Counter(b["count/" + path]["moves"][0] for b in blocks)
        print(f"{label:29} {moves['write']:5}  {moves['retrieve']:8} {moves['ask']:5} {moves['read']:5}")
    print("\nThree histories per block    right  wrong  limit    reads  retrieves  asks")
    for mode in enough.MODES:
        group = [b[mode + "/" + k] for b in blocks for k in ("only", "thanks", "edit")]
        results = Counter(p["outcome"] for p in group)
        moves = Counter(m for p in group for m in p["moves"])
        print(f"{mode:28} {results['right']:5}  {results['wrong']:5}  {results['limit']:5}"
              f"    {moves['read']:5}  {moves['retrieve']:9}  {moves['ask']:4}")
    print("\nOpposite decisions       both right     first differing evidence    solved via")
    print("                                    packet  archive  reply  none  archive alone")
    pairs = [(m, m + "/thanks", m + "/edit") for m in enough.MODES]
    pairs += [("outage", "count/offline-thanks", "count/offline-edit"),
              ("conflict", "count/conflict-a", "count/conflict-b")]
    for label, left, right in pairs:
        split, both, alone = Counter(), 0, 0
        for block in blocks:
            a, b = block[left], block[right]
            first = source(a, b)
            split[first] += 1
            solved = a["outcome"] == b["outcome"] == "right"
            both += solved
            alone += solved and first == "retrieve" and "ask" not in a["moves"] + b["moves"]
        print(f"{label:24} {both:4}/{len(blocks):<4} {split['packet']:7} {split['retrieve']:8}"
              f" {split['user']:6} {split['none']:5} {alone:14}")
    finals = [b["count/final"] for b in blocks]
    direct = sum(p["moves"] == ["write"] and p["outcome"] == "right" for p in finals)
    print(f"\nWith a final instruction · {direct}/{len(blocks)} delivered correctly in one write")
    print("Each history pays for its own actions, even when a model decision is shared.")
    print("The main histories are a single message, a thank-you and a reversal.")
    print("Pairs compare the latter two, except conflict (two possible rulings).")
    print("Archive alone = both right after retrieval without interrupting the customer.")
    print("Copy and plain share the single-message decision. Outage and conflict use counts.")


def show(block, names):
    previous = None
    for name in names or ("count/thanks", "count/edit"):
        if name not in block:
            raise ValueError("Choose from " + ", ".join(sorted(block)))
        p = block[name]
        if p["initial"] != previous:
            print(("\n" if previous else "") + p["initial"])
            previous = p["initial"]
        print(f"\n--- {name} · decision IDs {p['calls']} ---")
        for event in p["events"][1:]:
            print(f"[{event['role']}] {event['text']}")
        print(f"Customer wanted {p['wanted']} · {p['outcome']} · cost {p['cost']}")


def live(args):
    if args.reuse and not args.out:
        raise ValueError("--reuse requires --out")
    root = args.out or Path("runs") / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = root / "enough.json"
    plan = {"study": "enough", "repeats": args.repeats or 0, "model": os.environ.get("NAMO_MODEL", "CLI default")}
    rows = schedule(plan["repeats"])
    if args.reuse:
        if path.is_symlink() or not path.is_file():
            raise ValueError("--reuse needs a prior enough.json")
        record = read(path)
        expect(all(record[k] == v for k, v in plan.items()), "resume model or design")
        expect(len(record["blocks"]) <= len(rows), "resume size")
    else:
        root.mkdir(parents=True, exist_ok=True)
        if any(root.iterdir()):
            raise ValueError("Use an empty output directory or --reuse")
        record = {**plan, "blocks": []}

    def flush():
        replace_note(path, (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode())

    sandbox(args.trust_code)
    print(f"Live · Codex CLI · {len(rows)} blocks · output {root}", flush=True)
    for i, row in enumerate(rows):
        if i < len(record["blocks"]):
            block(row, saved=record["blocks"][i])
            continue
        if "pending" not in record:
            record["pending"] = []
            flush()
        data, _ = block(row, model=Codex(), trust=args.trust_code, pending=record["pending"], flush=flush)
        record["blocks"].append(data)
        del record["pending"]
        flush()
        print(f"{i+1}/{len(rows)} · {len(data['calls'])} decisions", flush=True)
    return record


def run(args):
    if args.path and not args.show:
        raise ValueError("--path requires --show")
    if not args.live and (args.out or args.repeats or args.reuse):
        raise ValueError("--out, --repeats and --reuse require --live")
    if args.live and (args.show or args.verify):
        raise ValueError("--show and --verify are for saved recordings")
    try:
        record = live(args) if args.live else read(args.record or RECORDING.with_name("enough.json"))
        blocks = list(audit(record, args.verify, args.trust_code))
        if args.show:
            if args.show > len(blocks):
                raise ValueError(f"Choose a block between 1 and {len(blocks)}")
            return show(blocks[args.show - 1], args.path)
        mode = "Live" if args.live else ("Verified" if args.verify else "Offline replay")
        calls = sum(len(b["calls"]) for b in record["blocks"])
        starts = sum(len({p["calls"][0] for p in b.values()}) for b in blocks)
        print(f"{mode} · {len(blocks)} blocks · {starts} starts · {calls} model calls in recording")
        report(blocks)
    except (KeyError, IndexError, AttributeError, TypeError) as exc:
        raise ValueError(f"Invalid enough recording ({exc})") from exc
