"""Hold the receiver's inputs fixed until a tool actually reveals new evidence."""
import base64
import contextlib
import copy
import io
import json
import re
import unittest
from unittest.mock import patch

from namo import ask, lookup, study
from namo.context import message, prompt
from namo.grading import SAMPLES
from namo.handoff import pack
from namo.replay import RECORDING
from namo.stockroom import expected, merged
from namo.storage import digest, read
from tests.test_cli import cli
from tests.test_handoff import FakeModel


class InputTests(unittest.TestCase):
    def test_grading_compares_one_set_of_bytes_with_both_customers(self):
        for bom, wanted in [(True, "bom-on"), (False, "bom-off")]:
            raw = [base64.b64encode(expected(merged(pages), bom=bom)) for pages in SAMPLES.values()]
            with patch("namo.grading.run", return_value=raw) as execute:
                self.assertEqual(ask.score({}, False), [wanted])
                execute.assert_called_once()

    def test_status_changes_one_byte_in_the_entire_first_request(self):
        base, log = ask.fixture()
        seen = set()
        for row in ask.design(1):
            packet, guidance = ask.inputs(row, log)
            self.assertEqual(len(packet.encode()), 512)
            first = prompt(base, "exporter.py", [], packet, guidance).encode()
            seen.add(first)
            for signal in ask.SIGNALS:
                other = ask.inputs(dict(row, signal=signal), log)
                second = prompt(base, "exporter.py", [], *other).encode()
                self.assertEqual(len(first), len(second))
                self.assertEqual(sum(x != y for x, y in zip(first, second)), int(row["signal"] != signal))
            for note in (None, *ask.NOTES.values(), ask.SMALL_TALK):
                events = ask.window(log, note, row["final"])
                symbol = "?" if row["signal"] == "unknown" else str(int((row["signal"] == "gap") != row["reverse"]))
                self.assertTrue(packet.splitlines()[0].endswith(" " + symbol))
                if row["signal"] == "unknown" or bool(note) == (row["signal"] == "gap"):
                    self.assertEqual(ask.marked_tail(events, mask=row["signal"] == "unknown",
                                                     reverse=row["reverse"]), packet)
            for key, note in ask.NOTES.items():
                self.assertEqual(note in packet, key == row["final"])
        self.assertEqual(len(seen), 36)

    def test_it_was_possible_to_keep_all_the_user_text(self):
        _, log = ask.fixture()
        opening = ask.window(log, ask.NOTES["bom-off"])
        self.assertEqual(len(pack(opening, 512, "users").encode()), 190)
        for policy, largest in [("users", 442), ("structured", 492)]:
            sizes = []
            for row in ask.design(1):
                note = ask.NOTES["bom-off" if row["final"] == "bom-on" else "bom-on"]
                events = ask.window(log, None if row["signal"] == "clear" else note, row["final"])
                packet = pack(events, 512, policy)
                sizes.append(len(packet.encode()))
                self.assertTrue(all(e["text"] in packet for e in events if e["role"] == "user"))
            self.assertEqual(max(sizes), largest)

    def test_byte_offsets_count_partly_cut_messages(self):
        tiny = ask.marked_tail([message("user", "a")])
        room = 512 - len(tiny.splitlines(keepends=True)[0].encode()) - len("[user] ")
        for extra in ("", "b"):
            note = ask.marked_tail([message("user", "🌱" + "a" * (room - 4) + extra)])
            self.assertTrue(note.splitlines()[0].endswith("1" if extra else "0"))
            self.assertNotIn("�", note)
            self.assertLessEqual(len(note.encode()), 512)


class BranchTests(unittest.TestCase):
    def setUp(self):
        self.base, self.log = ask.fixture()
        self.spec = next(r for r in lookup.design(1) if r["final"] == "silent")
        self.question = {"tool": "ask", "path": "", "text": "Which format?"}

    def check(self, row, verify=False):
        ledger = {"tests": {}, "grades": {}, "requests": {}}
        for _, files, arm in study.arms(row, self.base):
            study.check_arm(arm, files, *ask.inputs(row, self.log), ledger, verify, False)

    def test_search_without_hits_is_a_shared_observation(self):
        search = {"tool": "search", "path": "", "text": "no_such_word"}
        model = FakeModel(search, self.question)
        row = lookup.trial(self.spec, model)
        self.check(row)
        self.assertTrue(lookup.looked(row))
        self.assertFalse(lookup.distinguished(row))
        self.assertEqual(len(model.calls), 2)
        for arm in row["branches"].values():
            self.assertEqual(arm["b"]["calls"], [0, 1])
            self.assertTrue(ask.asked(arm))
        row["branches"]["bom-off"]["b"]["events"][-1]["text"] = "different decision"
        with self.assertRaisesRegex(ValueError, "shared decision"):
            self.check(row)

    def test_fork_on_read_and_exact_prompt_including_closed_filename(self):
        first = {"tool": "read", "path": self.spec["name"], "text": ""}
        model = FakeModel(first, self.question, self.question, self.question)
        row = lookup.trial(self.spec, model)
        self.check(row)
        self.assertTrue(lookup.distinguished(row))
        self.assertEqual(len(model.calls), 4)
        self.assertIn(self.spec["name"], model.calls[0])
        for i, (world, text) in enumerate(lookup.WORLDS.items(), 1):
            self.assertNotIn(text, model.calls[0])
            self.assertIn(text, model.calls[i])
            self.assertEqual(row["branches"][world]["b"]["calls"], [0, i])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            study.show(row)
        self.assertEqual(output.getvalue().split("\n\n--- ", 1)[0], model.calls[0])
        row["branches"]["bom-on"]["b"]["events"][0]["text"] += "!"
        with self.assertRaisesRegex(ValueError, "tool observation"):
            self.check(row)

    def test_failed_write_cannot_create_a_different_world(self):
        model = FakeModel({"tool": "write", "path": "exporter.py", "text": "pass"}, self.question)
        with patch("namo.agent.check_export", side_effect=ValueError("bad")):
            row = lookup.trial(self.spec, model)
        self.check(row)
        self.assertFalse(ask.asked(row["branches"]["bom-on"]))
        with patch("namo.study.check_export", return_value="ok"), self.assertRaisesRegex(ValueError, "export checks"):
            self.check(row, verify=True)
        row["branches"]["bom-off"]["b"]["events"][1]["text"] = "invented feedback"
        with self.assertRaisesRegex(ValueError, "inconsistent public"):
            self.check(row)

    def test_audit_checks_order_input_completeness_and_grades(self):
        rows = [ask.trial(spec, FakeModel(self.question)) for spec in ask.design(1)]
        rec = {"study": "ask", "repeats": 1, "rows": rows, "base_sha256": digest(self.base)}
        study.audit(rec)
        for edit in ("input_sha256", "fits", "repeat", "text", "missing"):
            bad = copy.deepcopy(rec)
            if edit == "text":
                del bad["rows"][0]["b"]["events"][0]["text"]
            elif edit == "missing":
                bad["rows"].pop()
            else:
                bad["rows"][0][edit] = ["bom-on"]
            with self.assertRaises(ValueError):
                study.audit(bad)

    def test_invalid_live_flags_do_not_call_a_model(self):
        for flags in [("--out", "tmp"), ("--live", "--verify"), ("--live", "--show", "1"),
                      ("--record", str(RECORDING)), ("--repeats", "1")]:
            result = cli("ask", *flags)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b"Traceback", result.stderr)


class RecordingTests(unittest.TestCase):
    def test_question_recording(self):
        rows = study.audit(read(RECORDING.with_name("ask.json")))
        self.assertEqual(len(rows), 144)
        self.assertEqual(len({r["input_sha256"] for r in rows}), 36)
        for frame, asks in [("plain", [0, 7, 0]), ("cost", [0, 8, 8])]:
            for signal, want in zip(ask.SIGNALS, asks):
                cell = [r for r in rows if r["frame"] == frame and r["signal"] == signal]
                self.assertEqual(sum(ask.asked(r) for r in cell if r["final"] == "silent"), want)
        finals = [r for r in rows if r["final"] != "silent"]
        self.assertEqual(sum(r["final"] in r["fits"] for r in finals), 96)
        self.assertEqual(sum(len(r["b"]["calls"]) for r in rows), 144)
        self.assertIn(b"144 recorded model calls", cli("ask").stdout)

    def test_opening_pair_is_a_one_byte_intervention(self):
        unknown, gap = (cli("ask", "--show", row).stdout.split(b"\n\n--- receiver ---")
                        for row in ("69", "107"))
        self.assertEqual(unknown[0].replace(b"?=unknown): ?", b"?=unknown): 1"), gap[0])
        self.assertIn(b"[write]", unknown[1])
        self.assertIn(b"[ask]", gap[1])

    def test_lookup_viewer_uses_the_first_matching_recorded_inputs(self):
        rows = study.audit(read(RECORDING.with_name("lookup.json")))
        self.assertEqual(len(rows), 48)
        base, log = ask.fixture()
        html = RECORDING.with_name("takeover.html").read_text(encoding="utf-8")
        data = json.loads(re.search(r'<script id="study" type="application/json">(.+?)</script>', html)[1])
        self.assertEqual(data["worlds"], lookup.WORLDS)
        self.assertEqual(set(data["cases"]), {"silent", "bom-on"})
        for final, excerpt in data["cases"].items():
            i, row = next((i, r) for i, r in enumerate(rows, 1)
                          if r["name"] == "customer.txt" and r["signal"] == "gap" and r["final"] == final)
            self.assertEqual(excerpt["index"], i)
            self.assertEqual(excerpt["branches"], row["branches"])
            for _, files, arm in study.arms(row, base):
                self.assertEqual(excerpt["request"], prompt(files, "exporter.py", [], *ask.inputs(row, log)))
                self.assertEqual(ask.fingerprint(excerpt["request"]), arm["input_sha256"])
            shown = cli("ask", "--lookup", "--show", str(i)).stdout
            self.assertEqual(shown.split(b"\n\n--- bom-on ---")[0], excerpt["request"].encode())

    def test_lookup_counts_stops_separately_from_incorrect_files(self):
        rows = study.audit(read(RECORDING.with_name("lookup.json")))
        self.assertEqual(sum(len(r["calls"]) for r in rows), 96)
        for r in rows:
            if r["final"] != "silent":
                self.assertEqual(len(r["calls"]), 1)
                self.assertTrue(lookup.solved(r))
                self.assertFalse(lookup.looked(r))
                continue
            self.assertTrue(lookup.distinguished(r))
            self.assertTrue(ask.asked(r["branches"]["unavailable"]))
            for i, (k, a) in enumerate(r["branches"].items(), 1):
                self.assertEqual(a["b"]["events"][0]["path"], r["name"])
                self.assertEqual(a["b"]["calls"], [0, i])
                if not ask.asked(a):
                    self.assertEqual(a["fits"], [k])
        output = cli("ask", "--lookup").stdout
        self.assertRegex(output, rb"gap\s+1/8\s+7\s+0\s+9\s+0")
        self.assertRegex(output, rb"unknown\s+8/8\s+16\s+0\s+0\s+0")

    def test_same_evidence_can_lead_to_different_actions_across_starts(self):
        rows = read(RECORDING.with_name("lookup.json"))["rows"]
        base, log = ask.fixture()
        files = {**base, "customer.txt": lookup.WORLDS["bom-off"]}
        first, second, repeat = (rows[i-1] for i in (5, 13, 24))
        for step in (0, 1):
            prompts = []
            for r in (first, second, repeat):
                events = r["branches"]["bom-off"]["b"]["events"]
                request = prompt(files, "exporter.py", events[:step], *ask.inputs(r, log))
                prompts.append(request.encode())
            self.assertEqual(prompts[0].replace(b"?=unknown): ?", b"?=unknown): 1"), prompts[1])
            self.assertEqual(prompts[1], prompts[2])
        self.assertEqual([ask.asked(r["branches"]["bom-off"]) for r in (first, second, repeat)],
                         [False, True, False])
