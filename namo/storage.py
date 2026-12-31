"""Persist a checkpoint separately from the private transcripts and evaluator."""
import hashlib
import json

from .stockroom import FILES, load


def put(path, text):
    path.write_text(text, encoding="utf-8")


def save(path, obj):
    put(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def snapshot(root, files, packet=None):
    root.mkdir(parents=True, exist_ok=False)
    for name in FILES:
        put(root / name, files[name])
    if packet is not None:
        put(root / "HANDOFF.md", packet)


def restore(root):
    files = load(root)
    packet = (root / "HANDOFF.md").read_bytes().decode("utf-8")
    return files, packet
