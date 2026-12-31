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

from namo.handoff import pack, structured
from namo.replay import RECORDING, audit
from namo.storage import read


def cli(*args, encoding="utf-8"):
    return subprocess.run([sys.executable, "-B", "-m", "namo", *args],
                          cwd=RECORDING.parents[1], capture_output=True, timeout=10, check=False,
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
        for n, size, verdict, match in [(241, 198, "format", b"dropped"),
                                        (242, 242, "pass", b"kept")]:
            result = cli("pack", "demo/events.json", "--budget", str(n), "--explain")
            self.assertEqual(result.returncode, 0, result.stderr)
            recording = read(demo / f"budget-{n}.json")
            self.assertEqual(recording["a"], live["a"])
            [row] = audit(recording)
            self.assertEqual(row["score"]["status"], verdict)
            self.assertEqual(row["score"]["budget"], n)
            self.assertEqual(len(result.stdout), size)
            self.assertEqual(result.stdout, row["packet"].encode())
            self.assertIn("[02] user · ".encode() + match + " · needs 242 B".encode(), result.stderr)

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

    def test_require_checks_ids_not_equal_or_overlapping_text(self):
        for latest in ("do not ship yet", "ship"):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "in.json"
                events = [{"role": "user", "text": text} for text in ("ship", latest)]
                path.write_text(json.dumps(events))
                _, needs = structured(events)
                args = ["pack", str(path), "--explain", "--budget", str(needs[2])]
                ok = cli(*args, "--require", "2")
                self.assertEqual(ok.returncode, 0, ok.stderr)
                self.assertIn(b"ship", ok.stdout)
                self.assertIn("[01] user · dropped".encode(), ok.stderr)
                bad = cli(*args, "--require", "2", "--require", "1")
                self.assertNotEqual(bad.returncode, 0)
                self.assertEqual(bad.stdout, b"")
                self.assertIn(f"--budget {needs[1]}".encode(), bad.stderr)

    def test_guard_preserves_output_on_failure_and_replaces_it_on_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "HANDOFF.md"
            path.write_bytes(b"old")
            cmd = ["pack", "demo/events.json", "--out", str(path)]
            for extra, message in [(["--require", "2", "--budget", "241"], b"--budget 242 (+1 B)"),
                                   (["--require", "3"], b"not a user"),
                                   (["--require", "2", "--policy", "summary"], b"structured"),
                                   (["--budget", "1"], b"Empty handoff")]:
                bad = cli(*cmd, *extra)
                self.assertNotEqual(bad.returncode, 0)
                self.assertEqual(bad.stdout, b"")
                self.assertIn(message, bad.stderr)
                self.assertEqual(path.read_bytes(), b"old")
            ok = cli(*cmd, "--require", "2", "--budget", "242")
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertEqual(ok.stdout, b"")
            self.assertEqual(path.read_bytes(), pack(read(RECORDING.parent / "events.json"), 242).encode())
            self.assertEqual(list(path.parent.iterdir()), [path])
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_do_not_overwrite_input_or_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, link = Path(tmp) / "in.json", Path(tmp) / "link"
            raw = (RECORDING.parent / "events.json").read_bytes()
            path.write_bytes(raw)
            link.symlink_to(path)
            for dest in (path, link):
                bad = cli("pack", str(path), "--out", str(dest))
                self.assertNotEqual(bad.returncode, 0)
                self.assertIn(b"--out", bad.stderr)
                self.assertEqual(path.read_bytes(), raw)
                self.assertTrue(link.is_symlink())

    def test_imported_ids_count_user_requests_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.jsonl"
            data = [{"type": "session_meta", "payload": {"id": "s"}},
                    {"type": "response_item", "payload": {"role": "user", "content": "private"}},
                    {"type": "event_msg", "payload": {"type": "user_message", "message": "Keep café."}}]
            path.write_text("\n".join(map(json.dumps, data)))
            res = cli("pack", str(path), "--from", "codex", "--require", "1")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout, "# Handoff\n\n## User requests\n- [01] Keep café.\n".encode())
            self.assertNotEqual(cli("pack", str(path), "--from", "codex", "--require", "3").returncode, 0)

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
