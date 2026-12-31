"""Persist a checkpoint separately from the private transcripts and evaluator."""
import hashlib
import json
import tempfile
from pathlib import Path

from .stockroom import FILES, load


def put(path, text):
    path.write_bytes(text.encode("utf-8"))


def replace_note(path, raw):
    """Write a complete private file next to its destination before replacing it."""
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        pending = Path(folder) / "note"
        pending.touch(mode=0o600)
        pending.write_bytes(raw)
        pending.replace(path)


def save(path, obj):
    put(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def apply(files, trace, target):
    files = files.copy()
    for event in trace["events"]:
        if event["role"] == "write":
            name, body = event["text"].split("\n", 1)
            if name != target or name != event["path"]:
                raise ValueError("Unexpected write target")
            files[name] = body
    return files


def snapshot(root, files, packet=None):
    if packet is not None and not packet.strip():
        raise ValueError("Empty handoff. Increase --budget before creating a checkpoint.")
    root.mkdir(parents=True, exist_ok=False)
    for name in FILES:
        put(root / name, files[name])
    if packet is not None:
        put(root / "HANDOFF.md", packet)


def restore(root):
    files = load(root)
    packet = (root / "HANDOFF.md").read_bytes().decode("utf-8")
    if not packet.strip():
        raise ValueError(f"Empty HANDOFF.md in {root}. Check the handoff before resuming.")
    return files, packet
