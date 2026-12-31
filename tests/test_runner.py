import shutil
import socket
import sys
import unittest
from pathlib import Path

from namo.agent import session
from namo.grading import grade
from namo.replay import RECORDING, apply
from namo.runner import run
from namo.stockroom import check_export, load
from namo.storage import read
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
