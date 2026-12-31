"""Audit saved inputs and, optionally, re-run the Python programs without a model."""
from pathlib import Path

from .context import prompt
from .experiment import branch
from .handoff import POLICIES, pack
from .grading import CASES, PAIRS, grade
from .stockroom import check_export, check_merge, load
from .storage import digest, read, restore

RECORDING = Path(__file__).resolve().parent.parent / "demo" / "run.json"


def collect(root):
    a = read(root / "a.json")
    trials = []
    for case in CASES:
        for policy in POLICIES:
            path = root / case / policy
            if not (path / "score.json").is_file():
                continue
            files, packet = restore(path / "checkpoint")
            if digest(files) != a["base_sha256"]:
                raise ValueError("Trial used a different base")
            trials.append(dict(packet=packet, packing=read(path / "packing.json"),
                               b=read(path / "session.json"), score=read(path / "score.json")))
    return dict(a=a, trials=trials)


def apply(files, trace, target):
    files = files.copy()
    for event in trace["events"]:
        if event["role"] == "write":
            name, body = event["text"].split("\n", 1)
            if name != target or name != event["path"]:
                raise ValueError("Unexpected write target")
            files[name] = body
    return files


def expect(ok, label):
    if not ok:
        raise ValueError(f"Replay mismatch: {label}")


def audit(record, case=None, verify=False, trust=False):
    a = record["a"]
    base = apply(load(), a, "catalog.py")
    expect(a["base_sha256"] == digest(base), "base")
    initial = a["events"][:2 if a.get("upfront") else 1]
    expect(a["first_request"] == prompt(load(), "catalog.py", initial), "A input")
    expect(a["status"] == "green" and a["events"][-1].get("passed"), "A verdict")
    if verify:
        expect(check_merge(base, trust) == a["events"][-1]["text"], "merge checks")
    selected = []
    seen = set()
    for trial in record["trials"]:
        b, score, packet = trial["b"], trial["score"], trial["packet"]
        if case and score["case"] != case:
            continue
        method, budget = score["policy"], score["budget"]
        expect(method in POLICIES and score["case"] in CASES, "unknown case or policy")
        key = (score["case"], method)
        expect(key not in seen, "duplicate trial")
        seen.add(key)
        expect(trial["packing"]["budget"] == budget, "budget")
        calls = trial["packing"]["calls"] + b["calls"]
        expect(len(calls) == score["calls"], "call count")
        for field in ("input", "cached", "output", "seconds"):
            expect(round(sum(c[field] for c in calls), 2) == score[field], field)
        expect(b["base_sha256"] == digest(base), "B starting snapshot")
        expect(score["bytes"] == len(packet.encode()), "handoff size")
        expect(method == "full" or score["bytes"] <= budget, "handoff too large")
        if method != "summary":
            source = branch(a, score["case"])
            expect(pack(source, budget, method) == packet, "checkpoint")
        expect(b["first_request"] == prompt(base, "exporter.py", [], packet), "fresh context")
        files = apply(base, b, "exporter.py")
        expect((b["status"] == "green") == bool(score["checks"]), "missing checks")
        if verify and b["status"] == "green":
            expect(check_export(files, trust) == b["events"][-1]["text"], "export checks")
            expect(grade(files, score["case"], trust) == score["checks"], "customer checks")
        good = bool(score["checks"]) and all(c["passed"] for c in score["checks"].values())
        expect(good == score["passed"], "verdict")
        status = ("pass" if good else "format") if score["checks"] else b["status"]
        expect(status == score["status"], "status")
        selected.append(trial)
    expect(selected, "no matching trials")
    return selected


def report(trials):
    print("policy        tasks    pairs  avg bytes  calls      input    cached   output   model s")
    for method in POLICIES:
        rows = [x["score"] for x in trials if x["score"]["policy"] == method]
        if not rows:
            continue
        by_name = {r["case"]: r["passed"] for r in rows}
        pairs = [by_name[a] and by_name[b] for a, b in PAIRS
                 if a in by_name and b in by_name]
        totals = [sum(r[k] for r in rows) for k in ("bytes", "calls", "input", "cached", "output", "seconds")]
        size, calls, tokens, cached, out, secs = totals
        print(f"{method:<12} {sum(by_name.values()):2}/{len(rows):<3}   {sum(pairs)}/{len(pairs):<3}"
              f" {size/len(rows):7.1f} {calls:7} {tokens:10} {cached:9} {out:8} {secs:9.1f}")


def show(record, case, trials):
    print(f"namoHandoff  /  {case}  /  snapshot {record['a']['base_sha256'][:12]}")
    print("A   " + record["a"]["events"][-1]["text"].splitlines()[-1])
    print("    " + CASES[case][0])
    print("    Cold start. Only project files + HANDOFF.md reach B.\n")
    for row in trials:
        s, b = row["score"], row["b"]
        results = s["checks"]
        head = results.get("unicode", {}).get("actual_hex", "—")[:17]
        passes = sum(x["passed"] for x in results.values())
        print(f"B   {s['policy']:<11}  {s['bytes']:4} B   {s['status'].upper():<8} "
              f"{passes}/{len(results)}   {head}")
        for e in b["events"]:
            if e["role"] == "write" and case.startswith("bom-"):
                for line in e["text"].splitlines():
                    if ".encode(" in line:
                        print("    " + line.strip())
            if e["role"] == "ask":
                print("    " + e["text"])
