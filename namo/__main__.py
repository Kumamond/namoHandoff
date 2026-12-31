"""Run from the repository root with python3 -m namo."""
import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .experiment import branch, prepare, run_trial
from .handoff import POLICIES, pack
from .model import Codex
from .replay import RECORDING, audit, collect, report, show
from .resume import resume
from .runner import sandbox
from .grading import CASES
from .storage import read, save, snapshot


def main():
    parser = argparse.ArgumentParser(prog="python3 -m namo", description=__doc__)
    sub = parser.add_subparsers(dest="cmd")
    for cmd, description in [
        ("replay", "Inspect a recording offline; optionally rerun checks"),
        ("demo", "Run one live scenario with Codex"),
        ("bench", "Run the paired live evaluation"),
        ("start", "Run A and save one checkpoint"),
        ("resume", "Run a new B from just a checkpoint"),
        ("pack", "Make HANDOFF.md from an event log"),
    ]:
        p = sub.add_parser(cmd, help=description)
        if cmd != "pack":
            p.add_argument("--trust-code", action="store_true",
                           help="Allow unsandboxed Python if no supported sandbox is available")
        if cmd in ("demo", "start", "replay"):
            p.add_argument("--case", choices=CASES, default=None if cmd == "replay" else "bom-on")
        if cmd in ("demo", "start", "bench", "pack"):
            p.add_argument("--budget", type=int, default=4096)
            if cmd in ("demo", "bench"):
                default = ["tail", "structured"] if cmd == "demo" else list(POLICIES)
                p.add_argument("--policies", choices=POLICIES, nargs="+", default=default)
            else:
                p.add_argument("--policy", choices=POLICIES, default="structured")
        if cmd in ("demo", "bench", "start", "resume"):
            p.add_argument("--out", type=Path)
        if cmd == "replay":
            p.add_argument("--record", type=Path, default=RECORDING)
            p.add_argument("--all", action="store_true")
            p.add_argument("--verify", action="store_true", help="Execute the recorded Python in isolation")
        if cmd == "resume":
            p.add_argument("checkpoint", type=Path)
        if cmd == "pack":
            p.add_argument("events", type=Path)
    args = parser.parse_args(sys.argv[1:] or ["replay"])
    if getattr(args, "budget", 1) <= 0:
        parser.error("--budget must be positive")
    if args.cmd == "replay":
        record = read(args.record)
        args.case = args.case or record["a"].get("upfront", "bom-on")
        trials = audit(record, None if args.all else args.case, args.verify, args.trust_code)
        print("Offline · " + ("re-executed checks" if args.verify else "recorded results"))
        if args.all:
            report(trials)
        else:
            show(record, args.case, trials)
        return
    if args.cmd == "pack":
        data = read(args.events)
        events = data["events"] if isinstance(data, dict) else data
        sys.stdout.write(pack(events, args.budget, args.policy, Codex()))
        return
    sandbox(args.trust_code)
    root = args.out or Path("runs") / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    if args.cmd in ("start", "resume") and root.exists() and any(root.iterdir()):
        parser.error("Use an empty output directory for start or resume")
    print(f"Live · Codex CLI · output {root}", flush=True)
    if args.cmd == "resume":
        resume(args.checkpoint, root, args.trust_code)
        return
    files, trace = prepare(root, args.trust_code, getattr(args, "case", None))
    if args.cmd == "start":
        events = branch(trace, args.case)
        packet = pack(events, args.budget, args.policy, Codex())
        snapshot(root / "checkpoint", files, packet)
        save(root / "events.json", events)
        print(f"Checkpoint ready · {len(packet.encode())} bytes · {root / 'checkpoint'}")
        return
    for case in ([args.case] if args.cmd == "demo" else CASES):
        for policy in args.policies:
            run_trial(root, case, policy, args.budget, args.trust_code)
    data = collect(root)
    save(root / "run.json", data)
    if args.cmd == "demo":
        show(data, args.case, audit(data, args.case))
    else:
        report(audit(data))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"namo: {exc}")
