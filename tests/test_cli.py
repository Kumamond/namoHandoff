"""Exercise the public commands without a model or network."""
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from namo.handoff import pack
from namo.replay import RECORDING, audit
from namo.storage import read


def cli(*args, encoding="utf-8"):
    return subprocess.run([sys.executable, "-B", "-m", "namo", *args],
                          cwd=RECORDING.parents[1], capture_output=True, timeout=10,
                          env=dict(os.environ, PYTHONIOENCODING=encoding, PATH=""))


class OfflineTests(unittest.TestCase):
    def test_offline_viewer_matches_all_four_receivers(self):
        folder = RECORDING.parent
        html = (folder / "index.html").read_text(encoding="utf-8")
        data = json.loads(re.search(r'<script id="run" type="application/json">(.+?)</script>', html)[1])
        rows = {**data["examples"], **data["budget"]}
        self.assertEqual(set(rows), {"tail", "structured", "budget-241", "budget-242"})
        for name, row in rows.items():
            slug = name if name.startswith("budget-") else "live"
            record = read(folder / (slug + ".json"))
            self.assertEqual(record["a"], data["a"])
            self.assertIn({k: row[k] for k in ("b", "score", "packet", "packing")}, record["trials"])
            self.assertEqual(row["source"], row["b"]["events"][0]["text"].split("\n", 1)[1])
            csv = base64.b64decode(row["csv"])
            self.assertEqual(csv.hex(" "), row["hex"])
            self.assertEqual(csv[:24].hex(" "), row["score"]["checks"]["unicode"]["actual_hex"])

    def test_explain_reproduces_both_recorded_inputs(self):
        demo = RECORDING.parent
        live = read(demo / "live.json")
        for n, size, verdict, match in [(241, 198, "format", b"no exact match"),
                                        (242, 242, "pass", b"verbatim")]:
            result = cli("pack", "demo/events.json", "--budget", str(n), "--explain")
            self.assertEqual(result.returncode, 0, result.stderr)
            recording = read(demo / f"budget-{n}.json")
            self.assertEqual(recording["a"], live["a"])
            [row] = audit(recording)
            self.assertEqual(row["score"]["status"], verdict)
            self.assertEqual(row["score"]["budget"], n)
            self.assertEqual(len(result.stdout), size)
            self.assertEqual(result.stdout, row["packet"].encode())
            self.assertIn("[02] user · ".encode() + match, result.stderr)

    def test_bytes_do_not_depend_on_the_terminal_encoding(self):
        events = [{"role": "user", "text": "请保留所有列"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.json"
            path.write_text(json.dumps(events), encoding="utf-8")
            for enc in ("utf-16-le", "gbk", "ascii"):
                result = cli("pack", str(path), "--budget", "64", encoding=enc)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, pack(events, 64).encode("utf-8"))
                self.assertLessEqual(len(result.stdout), 64)

    def test_readable_errors_for_invalid_files_and_options(self):
        for args, hint in [(("pack", "demo/live.json"), b"replay --record"),
                           (("replay", "--record", "demo/events.json"), b"namo pack"),
                           (("replay", "--case", "bom-off", "--all"), b"--case"),
                           (("start", "--budget", "106"), b"No model was called"),
                           (("sweep", "--budget", "0"), b"positive")]:
            result = cli(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(hint, result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
        for event in ({}, None, {"role": "write", "text": "x"}, {"role": "test", "text": " "}):
            with self.assertRaisesRegex(ValueError, "Event #2"):
                pack([{"role": "user", "text": "continue"}, event])

    def test_sweep_and_first_differing_byte(self):
        result = cli("sweep", "--budget", "241", "242")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, rb"241\s+structured\s+11/12\s+5/6\s+12/12")
        self.assertRegex(result.stdout, rb"242\s+structured\s+12/12\s+6/6\s+12/12")
        self.assertIn(b"offset 12", cli("replay", "--case", "lines-lf").stdout)
