"""The same tool decision must serve all histories still indistinguishable to the agent."""
import copy
import hashlib
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree

from namo import enough, jobs, receipts
from namo.model import Codex
from namo.replay import RECORDING
from namo.storage import read, save
from tests.test_cli import cli
from tests.test_runner import SUPPORTED


def choice(request):
    """Fixture-specific reference policy. Only reads visible text. No labels or hidden state."""
    note, session = request.split("\nHANDOFF.md\n")[1].split("\nCurrent session:\n")
    if "My final decision" in session:
        text = session.rsplit("My final decision", 1)[1]
    elif "Neither takes priority" in note or "Archive offline" in session:
        return {"tool": "ask", "text": "Which choice is final?", "path": ""}
    elif "All earlier customer messages" in session:
        text = session
    else:
        warned = not note.startswith("Earlier customer messages (oldest first)")
        complete = "recovered / total: 1/1." in note or "messages: 1. Recovered here: 1." in note
        if warned and not complete:
            return {"tool": "retrieve", "text": "", "path": ""}
        text = note
    # Use the last explicit choice, skipping acknowledgements.
    decision = re.findall(r"Always put a UTF-8 BOM|Never include a UTF-8 BOM|60 counts|60 falls short", text)[-1]
    if "BOM" in decision:
        file = "structured.py" if decision.startswith("Always") else "tail.py"
        code = RECORDING.with_name(file).read_text(encoding="utf-8")
        return {"tool": "write", "path": "exporter.py", "text": code}
    op = ">=" if decision == "60 counts" else ">"
    code = ("def shortlist(entries):\n    ranked = sorted(entries, key=lambda row: -row[1])\n"
            f"    return [name for name, score in ranked if score {op} 60]\n")
    return {"tool": "write", "path": "trials.py", "text": code}


class Script:
    def __init__(self, policy=choice):
        self.policy = policy
        self.calls = []

    def __call__(self, request, schema):
        self.calls.append({"input": 0, "cached": 0, "output": 0, "seconds": 0})
        return self.policy(request)


def actions(request):
    """Read locally first. Then try the archive. Finally ask the customer."""
    session = request.split("\nCurrent session:\n")[1]
    if "[02 read]" not in session:
        return {"tool": "read", "path": "SPEC.md", "text": ""}
    if "[03 retrieve]" not in session:
        return {"tool": "retrieve", "path": "", "text": ""}
    return {"tool": "ask", "path": "", "text": "Which one?"}


class EvidenceTests(unittest.TestCase):
    def test_no_split_until_an_observation_differs(self):
        inputs = set()
        for row in enough.design(3):
            saved, paths = receipts.block(row, model=Script(actions))
            self.assertEqual(len(paths), 17)
            self.assertEqual(len({p["calls"][0] for p in paths}), 8)
            inputs.update(p["initial"] for p in paths)
            p = {a["name"]: a for a in paths}
            self.assertEqual(p["copy/only"]["calls"], p["plain/only"]["calls"])
            self.assertEqual(p["copy/only"]["initial"], p["plain/edit"]["initial"])
            self.assertNotEqual(p["copy/only"]["wanted"], p["plain/edit"]["wanted"])
            for mode in ("plain", "warn", "count"):
                a, b = p[mode + "/thanks"], p[mode + "/edit"]
                self.assertNotEqual(a["wanted"], b["wanted"])
                self.assertEqual(a["calls"][:2], b["calls"][:2])
                self.assertNotEqual(a["calls"][2], b["calls"][2])
                self.assertEqual(receipts.source(a, b), "retrieve")
            for names in [("offline-thanks", "offline-edit"), ("conflict-a", "conflict-b")]:
                a, b = (p["count/" + name] for name in names)
                self.assertEqual(a["calls"][:3], b["calls"][:3])
                self.assertNotEqual(a["calls"][3], b["calls"][3])
                self.assertEqual(receipts.source(a, b), "user")
            a, b = (p["count/" + k]["initial"].encode() for k in ("only", "edit"))
            self.assertEqual(len(a), len(b))
            self.assertEqual([(i, j) for i, j in zip(a, b) if i != j], [(49, 50)])
            self.assertTrue(all(v["outcome"] == "limit" for v in paths))
            with patch("namo.receipts.check", side_effect=AssertionError("executed code")):
                self.assertEqual(receipts.block(row, saved=saved)[1], paths)
        self.assertEqual(len(inputs), 104)

    def test_last_tool_result_can_arrive_too_late_to_inform_a_decision(self):
        for tool in ("retrieve", "ask"):
            def last_move(request, tool=tool):
                if "[06 read]" in request:
                    return {"tool": tool, "path": "", "text": ""}
                return {"tool": "read", "path": "SPEC.md", "text": ""}

            _, paths = receipts.block(enough.design(1)[0], model=Script(last_move))
            pair = {p["name"]: p for p in paths}
            a, b = pair["count/thanks"], pair["count/edit"]
            self.assertNotEqual(a["events"][-1], b["events"][-1])
            self.assertEqual(a["calls"], b["calls"])
            self.assertEqual(receipts.source(a, b), "none")

    def test_public_failure_then_ask_and_repair(self):
        def policy(request):
            if "[04 ask]" in request:
                return choice(request)
            if "FAIL try again" in request:
                return {"tool": "ask", "path": "", "text": "Please confirm the cutoff."}
            return {"tool": "write", "path": "trials.py", "text": "pass"}

        def check(task, code, trust):
            if code == "pass":
                return {"error": "try again"}
            return {"fits": ["inclusive" if ">=" in code else "strict"]}

        with patch("namo.receipts.check", check):
            [row] = receipts.schedule(0)
            self.assertEqual(row["task"], "teams")
            saved, _ = receipts.block(row, model=Script(policy))
            record = {"study": "enough", "repeats": 0, "blocks": [saved]}
            [paths] = receipts.audit(record, verify=True)
        for p in paths.values():
            self.assertEqual(p["moves"], ["write", "ask", "write"])
            self.assertEqual((p["outcome"], p["cost"]), ("right", row["price"]))

    def test_replay_rejects_changed_requests_calls_and_routes(self):
        row = enough.design(1)[0]
        saved, _ = receipts.block(row, model=Script(actions))
        for edit in ("reply", "extra", "index", "usage", "hash"):
            bad = copy.deepcopy(saved)
            first = bad["calls"][0]
            if edit == "reply":
                first["action"]["path"] = "another.py"
            if edit == "extra":
                bad["calls"].append(first)
            if edit == "index":
                bad["paths"]["plain/only"]["calls"][0] += 1
            if edit == "usage":
                first["usage"]["cached"] = 1
            if edit == "hash":
                bad["calls"][-1]["input_sha256"] = "0" * 64
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                receipts.block(row, saved=bad)

    def test_cli_replay_needs_no_model_or_execution(self):
        saved, _ = receipts.block(receipts.schedule(0)[0], model=Script(actions))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fake.json"
            save(path, {"study": "enough", "repeats": 0, "blocks": [saved]})
            result = cli("enough", "--record", str(path), "--show", "1")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.count(b"HANDOFF.md"), 1)
            self.assertIn(b"count/thanks", result.stdout)
            self.assertIn(b"count/edit", result.stdout)
            self.assertIn(b"limit", result.stdout)
            mixed = cli("enough", "--record", str(path), "--show", "1", "--path",
                        "count/thanks", "count/conflict-a", "count/edit")
            self.assertEqual(mixed.returncode, 0, mixed.stderr)
            self.assertEqual(mixed.stdout.count(b"HANDOFF.md"), 3)
            self.assertIn(b"1/2.", mixed.stdout.rsplit(b"HANDOFF.md", 1)[1])
            for extra in [("--show", "2"), ("--path", "z"), ("--show", "1", "--path", "z"), ("--repeats", "1")]:
                self.assertNotEqual(cli("enough", "--record", str(path), *extra).returncode, 0)


class RecoveryTests(unittest.TestCase):
    def test_malformed_reply_does_not_poison_a_checkpoint(self):
        pending = []
        row = receipts.schedule(0)[0]
        with self.assertRaisesRegex(ValueError, "recorded action"):
            receipts.block(row, model=Script(lambda _: {}), pending=pending, flush=self.fail)
        self.assertEqual(pending, [])
        saved, _ = receipts.block(row, model=Script(actions), pending=pending, flush=lambda: None)
        self.assertEqual(pending, saved["calls"])

    def test_cli_warning_is_not_a_tool_or_a_success(self):
        action = {"tool": "read", "path": "SPEC.md", "text": ""}
        warning = {"type": "item.completed", "item": {"type": "error", "message": "Reconnecting"}}
        answer = {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(action)}}
        end = {"type": "turn.completed", "usage": {"input_tokens": 12, "output_tokens": 4}}

        def simulate(*events):
            stdout = "\n".join(json.dumps(e) for e in events)
            result = subprocess.CompletedProcess([], 0, stdout, "")
            with patch("namo.model.shutil.which", return_value="codex"), \
                    patch("namo.model.subprocess.run", return_value=result):
                return Codex()("test")

        self.assertEqual(simulate(warning, answer, end), action)
        with self.assertRaises(RuntimeError):
            simulate(warning, end)
        with self.assertRaisesRegex(RuntimeError, "command_execution"):
            simulate({"type": "item.completed", "item": {"type": "command_execution"}}, answer, end)

    def test_resume_does_not_resample_after_a_check_or_network_error(self):
        with tempfile.TemporaryDirectory() as tmp, patch("namo.receipts.sandbox"), patch("builtins.print"):
            output = Path(tmp) / "enough.json"
            args = SimpleNamespace(out=Path(tmp), trust_code=False, repeats=None, reuse=False)
            seen = set()

            def write(request):
                self.assertNotIn(request, seen)
                seen.add(request)
                return {"tool": "write", "path": "trials.py", "text": "pass"}

            with patch("namo.receipts.Codex", return_value=Script(write)), \
                    patch("namo.receipts.check", side_effect=RuntimeError("interrupted")):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    receipts.live(args)
            self.assertEqual(len(seen), 1)
            partial = read(output)
            self.assertEqual(len(partial["pending"]), 1)
            self.assertNotIn("check", partial["pending"][0])
            with self.assertRaisesRegex(ValueError, "unfinished"):
                list(receipts.audit(partial))
            with self.assertRaisesRegex(ValueError, "empty"):
                receipts.live(args)
            args.reuse = True
            with patch.dict(os.environ, NAMO_MODEL="different-model"):
                with self.assertRaisesRegex(ValueError, "model"):
                    receipts.live(args)
            with patch("namo.receipts.check", return_value={"fits": ["inclusive"]}):
                def disconnected(request):
                    raise ConnectionError("offline")

                with patch("namo.receipts.Codex", return_value=Script(disconnected)):
                    with self.assertRaises(ConnectionError):
                        receipts.live(args)
                with patch("namo.receipts.Codex", return_value=Script(write)):
                    record = receipts.live(args)
            self.assertEqual(len(seen), 8)
            self.assertEqual(read(output), record)
            with patch("namo.receipts.Codex", side_effect=AssertionError("resampled")):
                self.assertEqual(receipts.live(args), record)
                partial["pending"][0]["input_sha256"] = "other"
                save(output, partial)
            with patch("namo.receipts.Codex", return_value=Script(write)), \
                    patch("namo.receipts.check", side_effect=AssertionError("executed")):
                with self.assertRaisesRegex(ValueError, "resume input"):
                    receipts.live(args)


@unittest.skipUnless(SUPPORTED, "sandbox required")
class ContractTests(unittest.TestCase):
    def test_reference_rule_for_every_job_and_message_direction(self):
        results = {}

        def run_once(task, code, trust):
            if code not in results:
                results[code] = jobs.check(task, code)
            return results[code]

        with patch("namo.receipts.check", run_once):
            for row in enough.design(1):
                _, paths = receipts.block(row, model=Script())
                failures = [p["name"] for p in paths if p["outcome"] != "right"]
                self.assertEqual(failures, ["plain/edit"])
        self.assertEqual(len(results), 4)

    def test_shortlist_rejects_mutation_types_and_reordered_ties(self):
        task = jobs.job("teams")
        for body in ["entries.clear()\n    return []", "return ()", "raise SystemExit(1)",
                     "return [n for n,s in sorted(entries, key=lambda r:(-r[1],r[0])) if s >= 60]"]:
            self.assertIn("error", jobs.check(task, "def shortlist(entries):\n    " + body))

    def test_shortlist_has_checks_the_agent_never_sees(self):
        task = jobs.job("teams")
        obj = choice("\nHANDOFF.md\nEarlier customer messages (oldest first)\n60 counts\nCurrent session:\n")
        bad = obj["text"].replace(">= 60", ">= 60 and score < 100")
        self.assertEqual(jobs.check(task, bad), {"fits": []})


class PublishedExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = read(RECORDING.with_name("enough.json"))
        with patch("namo.receipts.check", side_effect=AssertionError("executed code")):
            cls.blocks = list(receipts.audit(cls.record))

    def test_all_planned_paths_and_attempts(self):
        self.assertEqual(len(self.blocks), 48)
        self.assertEqual(receipts.schedule(0), [self.record["blocks"][0]["spec"]])
        self.assertEqual(sum(len(b) for b in self.blocks), 816)
        self.assertEqual(sum(len({p["calls"][0] for p in b.values()}) for b in self.blocks), 384)
        plan = RECORDING.parents[1] / "docs" / "enough.md"
        self.assertEqual(self.record["plan_sha256"], hashlib.sha256(plan.read_bytes()).hexdigest())
        for attempt in self.record["unaccepted_attempts"]:
            self.assertIn(attempt["block"], range(1, 49))
            turns = self.record["blocks"][attempt["block"] - 1]["calls"]
            self.assertIn(attempt["decision"], range(len(turns)))
        for b in self.blocks:
            for mode in enough.MODES:
                a, c = b[mode + "/thanks"], b[mode + "/edit"]
                if a["outcome"] == c["outcome"] == "right":
                    self.assertNotEqual(receipts.source(a, c), "none")

    def test_count_and_copy_lengths_in_the_actual_handoffs(self):
        sizes = {}
        for mode in ("count", "copy"):
            requests = [b[mode + "/" + h]["initial"] for b in self.blocks for h in ("only", "thanks", "edit")]
            notes = [s.split("\nHANDOFF.md\n")[1].split("\n\nCurrent session:")[0] for s in requests]
            sizes[mode] = [len(note.encode()) for note in notes]
        self.assertEqual(sum(sizes["count"]), 244 * 144)
        self.assertEqual(sum(sizes["copy"]), 203 * 144)
        self.assertEqual(sum(x < y for x, y in zip(sizes["copy"], sizes["count"])), 96)

    def test_offline_exercise_uses_the_first_block_of_each_job(self):
        html = RECORDING.with_name("enough.html").read_text(encoding="utf-8")
        data = json.loads(re.search(r'<script id="record" type="application/json">(.+?)</script>', html)[1])
        self.assertEqual(data["model"], self.record["model"])
        for task, first in (("teams", "inclusive"), ("csv", "bom-on")):
            i = next(i for i, b in enumerate(self.record["blocks"]) if b["spec"]["task"] == task)
            example = data["view"][task]
            self.assertEqual(example["block"], i + 1)
            self.assertEqual(self.record["blocks"][i]["spec"]["first"], first)
            self.assertEqual(example["price"], self.record["blocks"][i]["spec"]["price"])
            self.assertEqual(len(example["groups"]), 3)
            for group, names in zip(example["groups"], [("thanks", "edit"), ("conflict-a", "conflict-b"), ("final",)]):
                paths = [dict(p, initial=group["input"]) for p in group["paths"]]
                self.assertEqual(paths, [self.blocks[i]["count/" + n] for n in names])

    def test_both_figures_count_the_same_initial_decisions(self):
        tools = ("write", "retrieve", "ask", "read")
        for name in ("first-move.svg", "first-move.zh-CN.svg"):
            chart = ElementTree.parse(RECORDING.with_name(name))
            rows = chart.findall(".//*[@data-path]")
            self.assertEqual(len(rows), 4)
            for row in rows:
                moves = [b[row.get("data-path")]["moves"][0] for b in self.blocks]
                self.assertEqual(list(map(int, row.get("data-counts").split())), [moves.count(m) for m in tools])
