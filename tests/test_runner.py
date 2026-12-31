import contextlib
import io
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from namo.__main__ import main
from namo.agent import session
from namo.experiment import run_trial
from namo.grading import grade
from namo.replay import RECORDING, apply, audit, collect
from namo.runner import run
from namo.stockroom import check_export, load
from namo.storage import read, restore, save, snapshot
from tests.test_handoff import FakeModel

SUPPORTED = ((sys.platform == "darwin" and shutil.which("sandbox-exec")) or
             (sys.platform == "linux" and shutil.which("bwrap")))


@unittest.skipUnless(SUPPORTED, "sandbox required")
class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.record = read(RECORDING)
        self.files = apply(load(), self.record["a"], "catalog.py")

    def test_same_export_can_pass_public_checks_and_fail_a_contract(self):
        row = next(r for r in self.record["trials"] if r["score"]["case"] == "bom-on"
                   and r["score"]["policy"] == "structured")
        files = apply(self.files, row["b"], "exporter.py")
        self.assertIn("4/4", check_export(files))
        self.assertTrue(all(c["passed"] for c in grade(files, "bom-on").values()))
        self.assertFalse(any(c["passed"] for c in grade(files, "bom-off").values()))

    def test_runtime_failure_does_not_abort_or_poison_a_run(self):
        live = read(RECORDING.parent / "live.json")
        row = live["trials"][1]
        edit = row["b"]["events"][0]
        edit["text"] = edit["text"].replace("    output =", "    assert len(rows) < 32\n    output =")
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            create_cache(root, live)
            folder = root / "bom-on" / "structured"
            (folder / "score.json").unlink()
            self.assertIn("4/4", check_export(load(folder / "code")))
            result = run_trial(root, "bom-on", "structured")
            self.assertEqual(result["status"], "runtime")
            self.assertFalse(result["passed"])
            self.assertEqual(result["checks"]["runtime"]["error"], "AssertionError")
            self.assertEqual(len(audit(collect(root, ["bom-on"], ["structured", "tail"]), verify=True)), 2)

    def test_budget_recordings_reexecute_both_customer_outcomes(self):
        for budget, passed in [(241, False), (242, True)]:
            record = read(RECORDING.parent / f"budget-{budget}.json")
            [row] = audit(record, verify=True)
            self.assertEqual(row["score"]["passed"], passed)

    def test_failed_edit_gets_feedback_and_can_be_repaired(self):
        def action(body):
            return {"tool": "write", "path": "catalog.py", "text": body}
        fake = FakeModel(action("def merge(pages): return []"), action(self.files["catalog.py"]))
        result = session(fake, load())
        self.assertIn("FAIL", fake.calls[1])
        self.assertEqual(result["status"], "green")

    def test_sandbox_rejects_host_data_writes_and_network(self):
        fixture = str(Path(__file__).resolve())
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            for statement in [f"open({fixture!r}).read()", "open('forbidden.txt', 'w')",
                              f"__import__('socket').create_connection({listener.getsockname()!r}, .2)"]:
                with self.subTest(statement=statement), self.assertRaises(ValueError):
                    self.files["catalog.py"] = f"def merge(pages):\n    {statement}\n    return []"
                    run(self.files, "merge", [[]])


def create_cache(root, record):
    base = apply(load(), record["a"], "catalog.py")
    snapshot(root / "base", base)
    save(root / "a.json", record["a"])
    for row in record["trials"]:
        folder = root / row["score"]["case"] / row["score"]["policy"]
        snapshot(folder / "checkpoint", base, row["packet"])
        snapshot(folder / "code", apply(base, row["b"], "exporter.py"))
        save(folder / "session.json", row["b"])
        save(folder / "score.json", row["score"])
        save(folder / "packing.json", row["packing"])


class CheckpointTests(unittest.TestCase):
    def test_empty_handoff_is_rejected_before_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input"
            with self.assertRaisesRegex(ValueError, "budget"):
                snapshot(path, load(), "")
            snapshot(path, load(), "Continue.")
            (path / "HANDOFF.md").write_bytes(b" \n")
            with self.assertRaisesRegex(ValueError, "Empty HANDOFF"):
                restore(path)

    def test_reuse_does_not_score_edited_code_or_repeat_an_interrupted_call(self):
        with tempfile.TemporaryDirectory() as tmp, patch("namo.experiment.subprocess.run") as child:
            root = Path(tmp)
            create_cache(root, read(RECORDING.parent / "live.json"))
            folder = root / "bom-on" / "tail"
            (folder / "score.json").unlink()
            (folder / "code" / "exporter.py").write_text("pass\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "differs from the session"):
                run_trial(root, "bom-on", "tail")
            (folder / "session.json").unlink()
            with self.assertRaisesRegex(ValueError, "Incomplete trial"):
                run_trial(root, "bom-on", "tail")
            child.assert_not_called()
            self.assertFalse((folder / "score.json").exists())

    def test_round_trip_preserves_crlf_and_unicode(self):
        files = dict(load(), **{"catalog.py": "# 库存\r\npass\r\n"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input"
            snapshot(path, files, "保留表头\r\n")
            self.assertEqual(restore(path), (files, "保留表头\r\n"))

    def test_cache_reuse_is_explicit_and_only_collects_selected_rows(self):
        with tempfile.TemporaryDirectory() as tmp, patch("namo.__main__.sandbox"), \
                patch("namo.model.Codex.__call__", side_effect=AssertionError("unexpected model call")):
            root = Path(tmp)
            live = read(RECORDING.parent / "live.json")
            create_cache(root, live)
            args = ["namo", "demo", "--out", tmp, "--policies", "structured"]
            with patch.object(sys, "argv", args), self.assertRaisesRegex(ValueError, "--reuse"):
                main()
            self.assertFalse((root / "run.json").exists())
            with patch.object(sys, "argv", args + ["--reuse"]), contextlib.redirect_stdout(io.StringIO()) as log:
                main()
            self.assertIn("Reusing bom-on / structured", log.getvalue())
            self.assertNotIn("tail", log.getvalue())
            self.assertEqual(read(root / "run.json")["trials"], live["trials"][1:])

    def test_standalone_resume_signals_unfinished_work(self):
        for status, action in [("ask", "ask"), ("limit", "read")]:
            model = FakeModel(*[{"tool": action, "path": "SPEC.md", "text": "Which format?"}] * 6)
            with tempfile.TemporaryDirectory() as tmp, patch("namo.__main__.sandbox"), \
                    patch("namo.resume.Codex", return_value=model), contextlib.redirect_stdout(io.StringIO()):
                path = Path(tmp)
                snapshot(path / "input", load(), "Continue.")
                args = ["namo", "resume", str(path / "input"), "--out", str(path / "out")]
                with patch.object(sys, "argv", args), self.assertRaisesRegex(RuntimeError, status):
                    main()
                self.assertEqual(read(path / "out" / "session.json")["status"], status)
