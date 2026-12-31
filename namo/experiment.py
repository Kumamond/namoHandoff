"""Branch a real, shared import stage into controlled customer scenarios."""
import subprocess
import sys
import tempfile
from pathlib import Path

from .agent import start
from .context import message, prompt
from .grading import CASES, grade, verdict
from .handoff import pack
from .model import Codex
from .stockroom import NEXT, load
from .storage import apply, digest, read, restore, save, snapshot


def prepare(root, trust=False, case=None):
    if not (root / "a.json").exists():
        print("A  implementing catalog.merge", flush=True)
        note = CASES[case][0] if case else None
        if note:
            print("   " + note, flush=True)
        files, trace = start(Codex(), trust, lambda line: print("A ", line, flush=True), note)
        if case:
            trace["upfront"] = case
        snapshot(root / "base", files)
        save(root / "a.json", {**trace, "base_sha256": digest(files)})
    files, trace = load(root / "base"), read(root / "a.json")
    if case and trace.get("upfront") != case:
        raise ValueError("Use a new output directory for this scenario.")
    if digest(files) != trace["base_sha256"] or files != apply(load(), trace, "catalog.py"):
        raise ValueError("Base snapshot changed")
    return files, trace


def branch(trace, case):
    if trace.get("upfront"):
        if trace["upfront"] != case:
            raise ValueError("A single-scenario checkpoint cannot be reused for a different case.")
        return [*trace["events"], message("user", NEXT)]
    # In the paired benchmark we insert a fixture message before the test output.
    # Every variant shares exactly the same code, model actions and checks.
    *before, tests = trace["events"]
    return [*before, message("user", CASES[case][0]), tests, message("user", NEXT)]


def run_trial(root, case, policy, budget=4096, trust=False):
    files, trace = prepare(root, trust)
    out = root / case / policy
    checkpoint = out / "checkpoint"
    session = out / "session.json"
    score_path = out / "score.json"
    if (session.exists() != (out / "code").is_dir() or
            checkpoint.exists() != (out / "packing.json").is_file() or
            (session.exists() and not checkpoint.exists()) or
            (score_path.exists() and not session.exists())):
        raise ValueError(f"Incomplete trial in {out}. Use a new output directory.")
    events = branch(trace, case)
    if not checkpoint.exists():
        summarizer = Codex()
        packet = pack(events, budget, policy, summarizer)
        snapshot(checkpoint, files, packet)
        save(out / "packing.json", {"calls": summarizer.calls, "budget": budget})
    files, packet = restore(checkpoint)
    packing = read(out / "packing.json")
    if packing["budget"] != budget:
        raise ValueError("Choose a different output directory for a different budget.")
    if digest(files) != trace["base_sha256"] or (policy != "summary" and pack(events, budget, policy) != packet):
        raise ValueError("Checkpoint mismatch")
    if not session.exists():
        print(f"\n{case} / {policy} · base {digest(files)[:12]}", flush=True)
        # Neutral paths. No case ID, history, mode or answer key in the child arguments.
        with tempfile.TemporaryDirectory(prefix="namo-") as tmp:
            folder = Path(tmp)
            snapshot(folder / "in", files, packet)
            cmd = [sys.executable, "-B", "-m", "namo.resume", str(folder / "in"), str(folder / "out")]
            subprocess.run(cmd + (["--trust-code"] if trust else []), check=True,
                           cwd=Path(__file__).resolve().parent.parent)
            snapshot(out / "code", load(folder / "out" / "code"))
            save(session, read(folder / "out" / "session.json"))
    b = read(session)
    if b["base_sha256"] != digest(files) or b["first_request"] != prompt(files, "exporter.py", [], packet):
        raise ValueError("Mismatched session")
    code = apply(files, b, "exporter.py")
    if code != load(out / "code"):
        raise ValueError(f"Saved code differs from the session in {out}")
    if score_path.exists():
        score = read(score_path)
        if (score["case"], score["policy"], score["budget"]) != (case, policy, budget):
            raise ValueError(f"Mismatched result in {out}")
        print(f"Reusing {case} / {policy} · {score['status'].upper()}", flush=True)
        return score
    checks = grade(code, case, trust) if b["status"] == "green" else {}
    status = verdict(b["status"], checks)
    calls = packing["calls"] + b["calls"]
    score = dict(case=case, policy=policy, budget=budget, bytes=len(packet.encode()),
                 status=status, passed=status == "pass", checks=checks, calls=len(calls),
                 **{k: round(sum(c[k] for c in calls), 2) for k in ("input", "cached", "output", "seconds")})
    save(score_path, score)
    detail = (checks["runtime"]["error"] if status == "runtime" else
              f"{sum(v['passed'] for v in checks.values())}/{len(checks)} customer checks")
    print(f"   {status.upper()} · {detail}", flush=True)
    return score
