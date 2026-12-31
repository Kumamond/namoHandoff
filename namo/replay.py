"""Audit saved inputs and, optionally, re-run the Python programs without a model."""
from pathlib import Path

from .agent import MAX_STEPS
from .context import message, prompt
from .experiment import branch
from .grading import CASES, PAIRS, SAMPLES, grade, verdict
from .handoff import POLICIES, pack
from .stockroom import START, check_export, check_merge, load
from .storage import apply, digest, read, restore

RECORDING = Path(__file__).resolve().parent.parent / "demo" / "run.json"


def collect(root, cases, policies):
    a = read(root / "a.json")
    trials = []
    for case in cases:
        for policy in policies:
            path = root / case / policy
            files, packet = restore(path / "checkpoint")
            if digest(files) != a["base_sha256"]:
                raise ValueError("Trial used a different base")
            trials.append({"packet": packet, "packing": read(path / "packing.json"),
                           "b": read(path / "session.json"), "score": read(path / "score.json")})
    return {"a": a, "trials": trials}


def expect(ok, label):
    if not ok:
        raise ValueError(f"Replay mismatch: {label}")


def check_session(trace, initial):
    events = trace["events"]
    expect(events[:len(initial)] == initial, "initial messages")
    steps = events[len(initial):]
    actions = 0
    previous = None
    for i, event in enumerate(steps):
        expect(isinstance(event.get("text"), str), "event text")
        role = event["role"]
        expect((role == "test") == (previous == "write"), "write/test sequence")
        if role == "test":
            expect(isinstance(event["passed"], bool), "test verdict")
        else:
            expect(role in ("ask", "read", "search", "write", "error"), "action")
            actions += 1
        if role == "ask" or (role == "test" and event["passed"]):
            expect(i == len(steps) - 1, "actions after session ended")
        previous = role
    expect(0 < actions <= MAX_STEPS and actions == len(trace["calls"]), "action count")
    expect(previous != "write", "missing public test")
    if previous == "test" and steps[-1]["passed"]:
        status = "green"
    elif previous == "ask":
        status = "ask"
    else:
        expect(actions == MAX_STEPS, "early stop")
        status = "limit"
    expect(trace["status"] == status, "session status")


def audit(record, case=None, verify=False, trust=False):
    a = record["a"]
    upfront = a.get("upfront")
    expect(upfront is None or upfront in CASES, "unknown upfront case")
    initial = [message("user", START)]
    if upfront:
        initial.append(message("user", CASES[upfront][0]))
    check_session(a, initial)
    base = apply(load(), a, "catalog.py")
    expect(a["base_sha256"] == digest(base), "base")
    expect(a["first_request"] == prompt(load(), "catalog.py", initial), "A input")
    expect(a["status"] == "green", "A verdict")
    if verify:
        expect(check_merge(base, trust) == a["events"][-1]["text"], "merge checks")
    selected = []
    seen = set()
    budgets = set()
    for trial in record["trials"]:
        b, score, packet = trial["b"], trial["score"], trial["packet"]
        method, budget = score["policy"], score["budget"]
        expect(method in POLICIES and score["case"] in CASES, "unknown case or policy")
        expect(not upfront or score["case"] == upfront, "wrong upfront case")
        key = (score["case"], method)
        expect(key not in seen, "duplicate trial")
        seen.add(key)
        expect(type(budget) is int and budget > 0 and trial["packing"]["budget"] == budget, "budget")
        budgets.add(budget)
        expect(len(budgets) == 1, "mixed budgets")
        if case and score["case"] != case:
            continue
        check_session(b, [])
        packing = trial["packing"]["calls"]
        expect(len(packing) == int(method == "summary"), "packing calls")
        calls = packing + b["calls"]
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
        checks = score["checks"]
        expect((b["status"] == "green") == bool(checks), "missing checks")
        if checks:
            if "runtime" in checks:
                expect(len(checks) == 1 and checks["runtime"]["passed"] is False, "runtime failure")
            else:
                expect(checks.keys() == SAMPLES.keys(), "incomplete customer checks")
                for result in checks.values():
                    expect(isinstance(result["passed"], bool), "customer verdict")
                    if result["passed"]:
                        expect(result["expected_hex"] == result["actual_hex"], "output bytes")
        if verify and b["status"] == "green":
            expect(check_export(files, trust) == b["events"][-1]["text"], "export checks")
            expect(grade(files, score["case"], trust) == checks, "customer checks")
        status = verdict(b["status"], checks)
        expect(score["passed"] is (status == "pass"), "verdict")
        expect(status == score["status"], "status")
        selected.append(trial)
    expect(selected, "no matching trials")
    if not upfront:
        expect(len(seen) == len(CASES) * len({p for _, p in seen}), "incomplete paired benchmark")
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
    timing = "given to A" if record["a"].get("upfront") else "inserted before the test log"
    print(f"    Customer request ({timing}): {CASES[case][0]}")
    print("    Cold start. Only project files + HANDOFF.md reach B.\n")
    for row in trials:
        s, b = row["score"], row["b"]
        results = s["checks"]
        sample = results.get("unicode", {})
        head = sample.get("actual_hex", "—")[:17]
        passes = sum(x["passed"] for x in results.values())
        result = f"{passes}/{len(results)}   {head}" if sample else results.get("runtime", {}).get("error", "")
        line = f"B   {s['policy']:<11}  {s['bytes']:4} B   {s['status'].upper():<8} {result}"
        print(line.rstrip())
        if sample and not sample["passed"] and not case.startswith("bom-"):
            for i, (want, got) in enumerate(zip(sample["expected_hex"].split(), sample["actual_hex"].split())):
                if want != got:
                    print(f"    Unicode sample at offset {i} · expected {want}, got {got}")
                    break
        if b["status"] == "green" and case.startswith("bom-"):
            for line in b["events"][-2]["text"].splitlines():
                if ".encode(" in line:
                    print("    " + line.strip())
        if b["status"] == "ask":
            print("    " + b["events"][-1]["text"])
