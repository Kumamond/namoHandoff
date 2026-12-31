"""An isolated process. It receives only a checkpoint and a destination."""
import sys
from pathlib import Path

from .agent import session
from .model import Codex
from .storage import digest, restore, save, snapshot


def resume(checkpoint, output, trust=False):
    files, packet = restore(checkpoint)
    before = digest(files)
    print(f"B  cold start · {len(packet.encode())} B · 0 previous chat messages", flush=True)
    trace = session(Codex(), files, packet, trust, lambda line: print("B ", line, flush=True))
    snapshot(output / "code", files)
    save(output / "session.json", {**trace, "base_sha256": before})
    return trace["status"]


if __name__ == "__main__":
    resume(Path(sys.argv[1]), Path(sys.argv[2]), "--trust-code" in sys.argv[3:])
