"""Measure literal retention, without running a model or candidate code."""
from .experiment import branch
from .grading import CASES, PAIRS
from .handoff import pack

BUDGETS = (128, 192, 224, 241, 242, 4096, 5248)


def measure(trace, budget, policy):
    notes = {case: pack(branch(trace, case), budget, policy) for case in CASES}
    kept = {case for case, text in notes.items() if CASES[case][0] in text}
    pairs = sum(a in kept and b in kept for a, b in PAIRS)
    return len(kept), pairs, len({text for text in notes.values() if text.strip()})


def sweep(trace, budgets):
    print("Offline · verbatim customer requests in the paired exercise · no model calls")
    print("bytes   policy       requests   pairs   distinct notes")
    for budget in budgets:
        for policy in ("tail", "users", "structured"):
            kept, pairs, unique = measure(trace, budget, policy)
            print(f"{budget:5}   {policy:11}  {kept:2}/{len(CASES)}      "
                  f"{pairs}/{len(PAIRS)}       {unique:2}/{len(CASES)}")
