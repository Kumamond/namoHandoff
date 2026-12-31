"""Run from the repository root with python3 -m namo."""
import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .context import message
from .experiment import branch, prepare, run_trial
from .grading import CASES
from .handoff import POLICIES, pack
from .model import Codex
from .replay import RECORDING, audit, collect, report, show
from .resume import resume
from .runner import sandbox
from .stockroom import NEXT
from .storage import read, save, snapshot
from .sweep import BUDGETS, sweep


def positive(value):
    if int(value) < 1:
        raise argparse.ArgumentTypeError("--budget must be positive")
    return int(value)


def arguments():
    parser = argparse.ArgumentParser(prog="python3 -m namo", description=__doc__)
    sub = parser.add_subparsers(dest="cmd")
    for cmd, description in [
        ("replay", "Inspect a recording offline or rerun its checks"),
        ("sweep", "Count verbatim customer requests across byte budgets offline"),
        ("pack", "Make HANDOFF.md from an event log"),
        ("demo", "Run one live scenario with Codex"),
        ("bench", "Run the paired live evaluation with Codex"),
        ("start", "Run A and save one checkpoint"),
        ("resume", "Run a new B from just a checkpoint"),
    ]:
        p = sub.add_parser(cmd, help=description, description=description)
        if cmd == "sweep":
            p.add_argument("--budget", type=positive, nargs="+", default=BUDGETS, metavar="BYTES",
                           help="One or more UTF-8 byte limits, e.g. 241 242 4096")
            continue
        if cmd != "pack":
            p.add_argument("--trust-code", action="store_true",
                           help="Allow unsandboxed Python if no supported sandbox is available")
        if cmd == "replay":
            p.add_argument("--record", type=Path, default=RECORDING, help="Recording JSON (default: demo/run.json)")
            select = p.add_mutually_exclusive_group()
            select.add_argument("--case", choices=CASES)
            select.add_argument("--all", action="store_true", help="Report every recorded case")
            p.add_argument("--verify", action="store_true", help="Execute the recorded Python in isolation")
            continue
        if cmd in ("demo", "start"):
            p.add_argument("--case", choices=CASES, default="bom-on")
        if cmd != "resume":
            p.add_argument("--budget", type=positive, default=4096, help="UTF-8 byte limit (default: 4096)")
            if cmd in ("demo", "bench"):
                default = ["tail", "structured"] if cmd == "demo" else list(POLICIES)
                p.add_argument("--policies", choices=POLICIES, nargs="+", default=default,
                               help="Compare selected policies. Summary calls Codex. Full is uncapped.")
                p.add_argument("--reuse", action="store_true", help="Continue a previous --out directory")
            else:
                p.add_argument("--policy", choices=POLICIES, default="structured",
                               help="Default: structured. Summary sends the log to Codex. Full is uncapped.")
        if cmd == "pack":
            p.add_argument("events", type=Path, help="JSON list of events with role and text (writes need path)")
            p.add_argument("--explain", action="store_true", help="Show verbatim user message matches on stderr")
        else:
            p.add_argument("--out", type=Path, help="Empty run directory (default: a new runs/ subdirectory)")
        if cmd == "resume":
            p.add_argument("checkpoint", type=Path)
    return parser.parse_args(sys.argv[1:] or ["replay"])


def replay(args):
    record = read(args.record)
    if not isinstance(record, dict) or "a" not in record or "trials" not in record:
        raise ValueError("Expected a recording such as demo/live.json. For event logs use 'namo pack'.")
    try:
        case = args.case or record["a"].get("upfront", "bom-on")
        trials = audit(record, None if args.all else case, args.verify, args.trust_code)
        print("Offline · " + ("re-executed checks" if args.verify else "recorded results"))
        if args.all:
            report(trials)
        else:
            show(record, case, trials)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f"Invalid recording in {args.record} ({exc})") from exc


def pack_log(args):
    data = read(args.events)
    if isinstance(data, dict) and "trials" in data:
        raise ValueError("Use 'namo replay --record' for recordings. Try 'namo pack demo/events.json'.")
    events = data.get("events") if isinstance(data, dict) else data
    packet = pack(events, args.budget, args.policy, Codex())
    raw = packet.encode("utf-8")
    if args.explain:
        limit = "uncapped" if args.policy == "full" else f"{args.budget} B"
        print(f"{args.policy} · {len(raw)} B used · {limit} limit", file=sys.stderr)
        for i, event in enumerate(events, 1):
            if event["role"] == "user":
                match = "verbatim" if event["text"] in packet else "no exact match"
                print(f"[{i:02d}] user · {match}", file=sys.stderr)
    if not packet.strip():
        raise ValueError("Empty handoff. Check the events or increase --budget.")
    sys.stdout.buffer.write(raw)
    if sys.stdout.isatty() and not raw.endswith(b"\n"):
        print()


def live(args):
    root = args.out or Path("runs") / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    policies = [args.policy] if args.cmd == "start" else list(dict.fromkeys(getattr(args, "policies", [])))
    if "structured" in policies and not pack([message("user", NEXT)], args.budget):
        raise ValueError("Increase --budget to fit the last user request. No model was called.")
    reuse = getattr(args, "reuse", False)
    if reuse:
        if not args.out or not (root / "a.json").is_file():
            raise ValueError("--reuse needs --out pointing to a previous run with a.json")
    elif root.exists() and (not root.is_dir() or any(root.iterdir())):
        hint = " Pass --reuse to continue this run." if args.cmd in ("demo", "bench") else ""
        raise ValueError("Use an empty output directory." + hint)
    sandbox(args.trust_code)
    print(f"{'Continuing' if reuse else 'Live'} · Codex CLI · output {root}", flush=True)
    if args.cmd == "resume":
        status = resume(args.checkpoint, root, args.trust_code)
        if status != "green":
            raise RuntimeError(f"Resume stopped ({status}). See {root / 'session.json'}")
        return
    files, trace = prepare(root, args.trust_code, getattr(args, "case", None))
    if args.cmd == "start":
        events = branch(trace, args.case)
        packet = pack(events, args.budget, args.policy, Codex())
        snapshot(root / "checkpoint", files, packet)
        save(root / "events.json", events)
        print(f"Checkpoint ready · {len(packet.encode())} bytes · {root / 'checkpoint'}")
        return
    if args.cmd == "bench" and trace.get("upfront"):
        raise ValueError("Use a paired benchmark directory, not a single-case demo.")
    cases = [args.case] if args.cmd == "demo" else CASES
    for case in cases:
        for policy in policies:
            run_trial(root, case, policy, args.budget, args.trust_code)
    data = collect(root, cases, policies)
    trials = audit(data)
    save(root / "run.json", data)
    if args.cmd == "demo":
        show(data, args.case, trials)
    else:
        report(trials)


def main():
    args = arguments()
    if args.cmd == "replay":
        replay(args)
    elif args.cmd == "sweep":
        sweep(read(RECORDING)["a"], args.budget)
    elif args.cmd == "pack":
        pack_log(args)
    else:
        live(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"namo: {exc}")
