import copy
import unittest

from namo.agent import session
from namo.context import message, prompt, transcript
from namo.experiment import branch
from namo.grading import CASES, PAIRS
from namo.handoff import ORIGINAL, pack, structured
from namo.replay import RECORDING, apply, audit
from namo.stockroom import load
from namo.storage import read
from namo.sweep import measure


class FakeModel:
    def __init__(self, *actions):
        self.actions = iter(actions)
        self.calls = []

    def __call__(self, request, schema=None):
        self.calls.append(request)
        return next(self.actions)


class PacketTests(unittest.TestCase):
    def setUp(self):
        self.events = [
            message("user", "客户要求保留 UTF-8 BOM。"),
            message("write", "x.py\npass", path="x.py"),
            message("test", "detail\n" * 1000 + "2 passed"),
            message("user", "继续导出。"),
        ]

    def test_works_in_bytes(self):
        for budget in [1, 2, 3, 15, 50, 64, 100, 4096]:
            for policy in ("tail", "summary", "structured", "users"):
                model = FakeModel({"summary": "库存🌱" * 1000})
                packet = pack(self.events, budget, policy, model)
                self.assertLessEqual(len(packet.encode()), budget)
                self.assertNotIn("�", packet)

    def test_source_refs_and_evidence(self):
        doc = pack(self.events)
        self.assertIn("[01] 客户要求保留 UTF-8 BOM。", doc)
        self.assertIn("[02] Updated x.py", doc)
        self.assertIn("[03] 2 passed", doc)
        self.assertNotIn("detail", doc)
        self.assertNotIn("BOM", pack(self.events, policy="tail"))
        self.assertEqual(pack(self.events, 1, "full"), transcript(self.events))

    def test_structured_thresholds_count_utf8_multiline_and_long_ids(self):
        sample = read(RECORDING.parent / "events.json")
        self.assertEqual(structured(sample, 1)[1], {5: 107, 2: 242, 1: 378})
        events = [message("user", "第一条\n🌱")] + [message("read", "skip")] * 98
        events += [message("user", "继续"), message("user", "redo")]
        _, costs = structured(events)
        self.assertEqual(set(costs), {1, 100, 101})
        for i, size in costs.items():
            line = f"- [{i:02d}] {events[i-1]['text']}"
            self.assertNotIn(line, pack(events, size - 1))
            self.assertIn(line, pack(events, size))
            self.assertEqual(len(pack(events, size).encode()), size)

    def test_rejects_invalid_settings(self):
        for budget in (0, -1):
            with self.assertRaises(ValueError):
                pack([], budget)
        with self.assertRaises(ValueError):
            pack([], policy="mystery")

    def test_structured_never_cuts_a_request_or_an_optional_section(self):
        events = read(RECORDING.parent / "events.json")
        newest = events[-1]["text"]
        for limit in range(1, 470):
            note = pack(events, limit)
            self.assertLessEqual(len(note.encode()), limit)
            if note:
                self.assertIn(newest, note)
                self.assertTrue(note.rstrip().endswith((newest, "Updated catalog.py", "checks passed.")))
        self.assertEqual(pack([message("user", "Do not " * 100)], 60), "")

    def test_session_is_bounded_and_paths_are_not_shell_commands(self):
        files = load()
        bad = {"tool": "write", "path": "../outside", "text": "surprise"}
        model = FakeModel(bad, {"tool": "read", "path": "catalog.py", "text": ""},
                          {"tool": "ask", "path": "", "text": "Which format?"})
        result = session(model, files, "Start export")
        self.assertEqual(files, load())
        self.assertEqual(result["status"], "ask")
        self.assertEqual(result["first_request"], prompt(files, "exporter.py", [], "Start export"))
        self.assertNotIn("Current session:", result["first_request"])
        self.assertEqual([e["role"] for e in result["events"]], ["error", "read", "ask"])
        self.assertEqual(session(FakeModel(*[bad]*6), files, "")["status"], "limit")


class RecordingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_data = read(RECORDING)

    def test_blind_baseline_identical_in_each_pair(self):
        for first, second in PAIRS:
            a, b = (branch(self.run_data["a"], name) for name in (first, second))
            self.assertEqual(pack(a, policy="tail"), pack(b, policy="tail"))
            self.assertNotEqual(pack(a), pack(b))
            self.assertIn(CASES[first][0], pack(a))

    def test_complete_and_consistent(self):
        rows = audit(self.run_data)
        pairs = [(r["score"]["case"], r["score"]["policy"]) for r in rows]
        self.assertCountEqual(pairs, [(c, p) for c in CASES for p in ORIGINAL])

    def test_users_only_baseline_reuses_identical_base(self):
        followup = read(RECORDING.with_name("users.json"))
        self.assertEqual(followup["a"], self.run_data["a"])
        trials = audit(followup)
        self.assertEqual(len(trials), 12)
        for row in trials:
            self.assertEqual(row["score"]["policy"], "users")
            self.assertTrue(row["score"]["passed"])
        self.assertEqual(sum(r["score"]["bytes"] for r in trials), 3600)
        self.assertEqual(measure(followup["a"], 199, "users"), (11, 5, 12))
        self.assertEqual(measure(followup["a"], 200, "users"), (12, 6, 12))

    def test_distinct_notes_can_still_lose_a_request(self):
        a = self.run_data["a"]
        self.assertEqual(measure(a, 106, "structured"), (0, 0, 0))
        self.assertEqual(measure(a, 107, "structured"), (0, 0, 1))
        self.assertEqual(measure(a, 241, "structured"), (11, 5, 12))
        self.assertEqual(measure(a, 242, "structured"), (12, 6, 12))
        self.assertEqual(measure(a, 4096, "tail"), (0, 0, 1))
        self.assertEqual(measure(a, 5247, "tail"), (11, 5, 12))
        self.assertEqual(measure(a, 5248, "tail"), (12, 6, 12))

    def test_rejects_incomplete_or_mixed_comparisons(self):
        rows = self.run_data["trials"]
        successes = [x for x in rows if x["score"]["passed"]]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            audit(dict(self.run_data, trials=successes))
        tail = [x for x in rows if x["score"]["policy"] == "tail"]
        self.assertEqual(len(audit(dict(self.run_data, trials=tail))), 12)
        bad = copy.deepcopy(self.run_data)
        row = bad["trials"][2]
        row["score"]["budget"] = row["packing"]["budget"] = 469
        with self.assertRaisesRegex(ValueError, "mixed budgets"):
            audit(bad)

    def test_rejects_mislabeled_requests_actions_and_outcomes(self):
        for label in ("request", "last test", "ask", "summary", "checks", "calls"):
            with self.subTest(label=label):
                record = read(RECORDING.parent / "live.json")
                a = record["a"]
                row = record["trials"][1]
                b, score = row["b"], row["score"]
                if label == "request":
                    a["events"][1]["text"] = CASES["bom-off"][0]
                    a["first_request"] = prompt(load(), "catalog.py", a["events"][:2])
                elif label == "last test":
                    b["events"][-1]["passed"] = False
                elif label == "ask":
                    b["status"] = "ask"
                    score.update(status="ask", passed=False, checks={})
                elif label == "summary":
                    score["policy"] = "summary"
                elif label == "checks":
                    del score["checks"]["empty"]
                else:
                    a["calls"].clear()
                with self.assertRaisesRegex(ValueError, "Replay mismatch"):
                    audit(record)

    def test_live_files_match_the_run(self):
        folder = RECORDING.parent
        live = read(folder / "live.json")
        events = branch(live["a"], "bom-on")
        self.assertEqual(events, read(folder / "events.json"))
        self.assertIn(CASES["bom-on"][0], live["a"]["first_request"])
        self.assertEqual(pack(events).encode(), (folder / "HANDOFF.md").read_bytes())
        base = apply(load(), live["a"], "catalog.py")
        self.assertEqual(base["catalog.py"], (folder / "catalog.py").read_text())
        for trial in audit(live):
            name = trial["score"]["policy"]
            files = apply(base, trial["b"], "exporter.py")
            self.assertEqual(files["exporter.py"], (folder / (name + ".py")).read_text())
            csv = (folder / (name + ".csv")).read_bytes()
            self.assertEqual(csv[:24].hex(" "), trial["score"]["checks"]["unicode"]["actual_hex"])
        self.assertEqual((folder / "structured.csv").read_bytes(),
                         b"\xef\xbb\xbf" + (folder / "tail.csv").read_bytes())

    def test_opposite_request_in_standalone_run(self):
        reverse = read(RECORDING.parent / "reverse.json")
        [trial] = audit(reverse)
        self.assertIn(CASES["bom-off"][0], reverse["a"]["first_request"])
        self.assertTrue(trial["score"]["passed"])
        self.assertNotIn(CASES["bom-on"][0], trial["b"]["first_request"])

    def test_rejects_incorrect_metrics_and_duplicate_rows(self):
        bad = copy.deepcopy(self.run_data)
        bad["trials"][0]["score"]["output"] += 1
        with self.assertRaisesRegex(ValueError, "output"):
            audit(bad)
        duplicate = self.run_data["trials"][:1] * 2
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit(dict(self.run_data, trials=duplicate))

    def test_rejects_extra_history(self):
        bad = copy.deepcopy(self.run_data)
        bad["trials"][0]["b"]["first_request"] += " Old session leak."
        with self.assertRaisesRegex(ValueError, "fresh context"):
            audit(bad)
