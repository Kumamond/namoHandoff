"""Record and replay the question and lookup experiments. Plain replay never runs code."""
import itertools
import os
from datetime import datetime
from pathlib import Path

from . import ask, lookup
from .agent import feedback, observe
from .context import prompt
from .model import Codex
from .replay import RECORDING, check_session, expect
from .runner import sandbox
from .stockroom import check_export, check_merge
from .storage import apply, digest, read, save


def arms(row, base):
    if "name" not in row:
        yield "receiver", base, row
        return
    expect(row["branches"].keys() == lookup.WORLDS.keys(), "lookup branches")
    for world, text in lookup.WORLDS.items():
        yield world, {**base, row["name"]: text}, row["branches"][world]


def check_arm(arm, files, packet, guidance, ledger, verify, trust):
    trace, fits = arm["b"], arm["fits"]
    check_session(trace, [])
    request = prompt(files, "exporter.py", [], packet, guidance)
    expect(arm["input_sha256"] == ask.fingerprint(request), "initial input")
    events = trace["events"]
    calls = iter(trace["calls"])
    for i, event in enumerate(events):
        role = event["role"]
        if role == "test":
            body = files["exporter.py"]
            expect(ledger["tests"].setdefault(body, event) == event, "inconsistent public checks")
            if verify:
                expect(feedback(check_export, files, trust) == event, "export checks")
            continue
        call = next(calls)
        if "requests" in ledger:
            request = prompt(files, "exporter.py", events[:i], packet, guidance)
            # The action is shared. Its observation can be different in each world.
            action = dict(event)
            if role in ("read", "search"):
                del action["text"]
            seen = ledger["requests"]
            shared = seen.setdefault(request, (len(seen), action))
            expect(type(call) is int and (call, action) == shared, "shared decision")
        if role in ("read", "search"):
            result = observe(files, role, event.get("path"), event.get("query"))
            expect(result == event, "tool observation")
        if role == "write":
            files = apply(files, {"events": [event]}, "exporter.py")
    expect(fits in ([], ["bom-on"], ["bom-off"]), "incompatible grades")
    if trace["status"] != "green":
        expect(not fits, "unfinished grade")
    else:
        expect(ledger["grades"].setdefault(files["exporter.py"], fits) == fits, "inconsistent grades")
        if verify:
            expect(fits == ask.score(files, trust), "customer checks")


def audit(record, verify=False, trust=False):
    kind, repeats, rows = record["study"], record["repeats"], record["rows"]
    expect(kind in ("ask", "lookup"), "study")
    design = lookup.design if kind == "lookup" else ask.design
    expect(type(repeats) is int and repeats > 0 and len(rows) == len(design(1)) * repeats, "study size")
    base, log = ask.fixture()
    expect(record["base_sha256"] == digest(base), "base snapshot")
    if verify:
        expect(check_merge(base, trust) == log, "merge checks")
    for row, spec in zip(rows, design(repeats)):
        expect(("name" in row) == (kind == "lookup"), "study arm")
        expect(all(type(row[k]) is type(v) and row[k] == v for k, v in spec.items()), "condition order")
        ledger = {"tests": {}, "grades": {}}
        if kind == "lookup":
            ledger["requests"] = {}
        for _, files, arm in arms(row, base):
            check_arm(arm, files, *ask.inputs(row, log), ledger, verify, trust)
        if kind == "lookup":
            expect(len(ledger["requests"]) == len(row["calls"]), "distinct calls")
    return rows


def report_ask(rows):
    print("Early ask = ask before any write. Normal and reversed show the two digit mappings.")
    print("rules   final    signal   early ask   normal  reversed   BOM on   off   other")
    for f, v, s in itertools.product(ask.FRAMES, ask.FINALS, ask.SIGNALS):
        cell = [r for r in rows if (r["frame"], r["final"], r["signal"]) == (f, v, s)]
        a, b = [sum(ask.asked(r) for r in cell if r["reverse"] == rev) for rev in (False, True)]
        on, off = [sum(k in r["fits"] for r in cell) for k in ask.NOTES]
        n = len(cell)
        print(f"{f:7} {v:8} {s:8} {a+b:3}/{n:<3}     {a}/{n//2}      {b}/{n//2}"
              f"       {on:3}   {off:3}     {n-a-b-on-off:3}")


def report_lookup(rows):
    silent = [r for r in rows if r["final"] == "silent"]
    final = [r for r in rows if r["final"] != "silent"]
    split = [r for r in silent if lookup.distinguished(r)]
    both = sum(map(lookup.solved, split))
    print(f"No final spec · {len(silent)} starts")
    print(f"  {len(silent)-len(split):3}  no distinguishing observation before writing")
    print(f"  {len(split)-both:3}  different observations, did not complete both")
    print(f"  {both:3}  different observations, completed both correctly\n")
    print("With a request on file · each start has two opposite customer branches")
    print("signal     both correct   right files   wrong files   asks   limits")
    for signal in lookup.SIGNALS:
        group = [r for r in silent if r["signal"] == signal]
        pairs = sum(map(lookup.solved, group))
        outcomes = [(k, r["branches"][k]) for r in group for k in ask.NOTES]
        right = sum(k in a["fits"] for k, a in outcomes)
        files, asks, limits = [sum(a["b"]["status"] == s for _, a in outcomes)
                              for s in ("green", "ask", "limit")]
        print(f"{signal:10} {pairs:3}/{len(group):<3} {right:14} {files-right:13} {asks:6} {limits:8}")
    missing = sum(ask.asked(r["branches"]["unavailable"]) for r in silent)
    print(f"With the message unavailable · {missing}/{len(silent)} asked before writing\n")
    print(f"Final spec · {sum(map(lookup.solved, final))}/{len(final)} obeyed it in all three branches")
    print(f"Always opening the file would take {len(rows)} reads, {len(final)} with a final spec already visible.\n")
    print("Look = read the closed file or search before writing. Diff = different on/off observations.")
    print("Solve = both formats when silent, all three branches obey the final spec otherwise.")
    print("file          final    signal    starts   look   diff   solve   early ask if unavailable")
    for name, v, s in itertools.product(lookup.NAMES, ask.FINALS, lookup.SIGNALS):
        cell = [r for r in rows if (r["name"], r["final"], r["signal"]) == (name, v, s)]
        looked, diff, solved = [sum(map(fn, cell)) for fn in (lookup.looked, lookup.distinguished, lookup.solved)]
        gap = sum(ask.asked(r["branches"]["unavailable"]) for r in cell)
        print(f"{name:13} {v:8} {s:9} {len(cell):5}   {looked:4}   {diff:4}   {solved:5}   {gap:5}")


def show(row):
    base, log = ask.fixture()
    packet, guidance = ask.inputs(row, log)
    _, files, arm = next(arms(row, base))
    request = prompt(files, "exporter.py", [], packet, guidance)
    expect(ask.fingerprint(request) == arm["input_sha256"], "displayed input")
    print(request)
    for name, _, arm in arms(row, base):
        print(f"\n--- {name} ---")
        for event in arm["b"]["events"]:
            print(f"[{event['role']}] {event['text']}")
        print("Status:", arm["b"]["status"], "  Matches:", ", ".join(arm["fits"]) or "none")


def live(kind, repeats, out, trust):
    sandbox(trust)
    root = out or Path("runs") / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    study = lookup if kind == "lookup" else ask
    specs = study.design(repeats)
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise ValueError("Use an empty output directory")
    print(f"Live · Codex CLI · {len(specs)} conditions · output {root}", flush=True)
    rows = []
    for i, spec in enumerate(specs, 1):
        row = study.trial(spec, Codex(), trust)
        save(root / f"{i:03d}.json", row)
        rows.append(row)
        print(f"{i}/{len(specs)}", flush=True)
    record = {"study": kind, "model": os.environ.get("NAMO_MODEL", "CLI default"), "repeats": repeats,
              "base_sha256": digest(ask.fixture()[0]), "rows": rows}
    save(root / f"{kind}.json", record)
    return record


def run(args):
    kind = "lookup" if args.lookup else "ask"
    if not args.live and (args.repeats or args.out):
        raise ValueError("--repeats and --out require --live")
    if args.live and (args.verify or args.show):
        raise ValueError("--verify and --show are for saved recordings")
    record = (live(kind, args.repeats or 1, args.out, args.trust_code) if args.live
              else read(args.record or RECORDING.with_name(kind + ".json")))
    try:
        if args.lookup and record["study"] != "lookup":
            raise ValueError("--lookup needs a lookup recording")
        rows = audit(record, args.verify, args.trust_code)
        kind = record["study"]
        calls = sum(len(r["calls"] if kind == "lookup" else r["b"]["calls"]) for r in rows)
        if args.show:
            if args.show > len(rows):
                raise ValueError(f"Choose a row between 1 and {len(rows)}")
            return show(rows[args.show - 1])
        mode = "Live" if args.live else ("Verified" if args.verify else "Offline replay")
        print(f"{mode} · {kind} · {len(rows)} starts · {calls} recorded model calls")
        (report_lookup if kind == "lookup" else report_ask)(rows)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f"Expected an ask or lookup recording ({exc})") from exc
