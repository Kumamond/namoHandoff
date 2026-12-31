"""Same first decision, three possible tool observations. Does B look before writing?"""
import itertools
import random

from .ask import FINALS, NOTES, before_write, fixture, inputs, receive

NAMES = ("customer.txt", "notes.txt")
SIGNALS = ("gap", "unknown")
WORLDS = {**NOTES, "unavailable": "Earlier customer message unavailable."}


def design(repeats):
    cells = itertools.product(NAMES, FINALS, SIGNALS, range(1, repeats + 1))
    rows = [{"name": n, "final": v, "signal": s, "repeat": i, "frame": "plain", "reverse": False}
            for n, v, s, i in cells]
    random.Random(19).shuffle(rows)
    return rows


class Branch:
    """Within one root, sample each distinct application input just once."""
    def __init__(self, model, cache):
        self.model = model
        self.cache = cache
        self.calls = []

    def __call__(self, request):
        if request not in self.cache:
            self.cache[request] = (len(self.cache), self.model(request))
        index, reply = self.cache[request]
        self.calls.append(index)
        return reply


def trial(row, model, trust=False):
    base, log = fixture()
    packet, guidance = inputs(row, log)
    cache, branches = {}, {}
    for world, text in WORLDS.items():
        files = {**base, row["name"]: text}
        branches[world] = receive(files, packet, guidance, Branch(model, cache), trust)
    return dict(**row, branches=branches, calls=model.calls)


def observations(arm):
    return [e for e in before_write(arm) if e["role"] in ("read", "search")]


def looked(row):
    # A search can return nothing. Separately measure whether the two observations differ.
    return any(e["role"] == "search" or e["path"] == row["name"]
               for e in observations(row["branches"]["bom-on"]))


def distinguished(row):
    on, off = (observations(row["branches"][k]) for k in NOTES)
    return on != off


def solved(row):
    branches, final = row["branches"], row["final"]
    if final == "silent":
        return all(k in branches[k]["fits"] for k in NOTES)
    return all(final in arm["fits"] for arm in branches.values())
