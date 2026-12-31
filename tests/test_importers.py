"""Small synthetic sessions. No installed clients, home directories or models."""
import json
import tempfile
import unittest
from pathlib import Path

from namo.handoff import pack
from namo.importers import user_events

CODEX = {"type": "session_meta", "payload": {"id": "s"}}
DSH = {"type": "session", "version": 4, "id": "s"}


def text(value, **flags):
    return dict(type="text", text=value, **flags)


def codex(kind="user_message", **payload):
    return {"type": "event_msg", "payload": dict(type=kind, **payload)}


def claude(uid, parent, content, **flags):
    return dict(type="user", sessionId="s", uuid=uid, parentUuid=parent,
                message={"role": "user", "content": content}, **flags)


def opencode(*parts):
    return {"info": {"id": "s"}, "messages": [
        {"info": {"role": "user", "sessionID": "s", "id": "a"}, "parts": list(parts)}]}


def dsh(seq, source, *parts):
    data = {"role": "user", "source": {"kind": source}, "content": list(parts)}
    return {"type": "user/message", "seq": seq, "surfaceOp": "append", "data": data}


class ImportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "private-file"

    def read(self, source, *rows):
        self.path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8-sig")
        return user_events(self.path, source)

    def test_codex_ignores_duplicate_context_and_joins_chunks_verbatim(self):
        context = {"type": "response_item", "payload": {"type": "message", "role": "user",
                   "content": [{"type": "input_text", "text": "system context"}]}}
        item = {"type": "UserMessage", "content": [text("  café"), {"type": "image"}, text("\r\n保留 ")]}
        events = self.read("codex", CODEX, context, codex("item_started", item=item),
                           codex("item_completed", thread_id="s", item=item),
                           codex("item_completed", item={"type": "AgentMessage", "text": "answer"}))
        self.assertEqual(events, [{"role": "user", "text": "  café\r\n保留 "}])
        with self.assertRaises(ValueError):
            self.read("codex", CODEX, context)

    def test_codex_legacy_preserves_repeated_requests_and_numbers_only_users(self):
        request = codex(message="again")
        events = self.read("codex", CODEX, request, codex("token_count"), request)
        self.assertEqual(events, [{"role": "user", "text": "again"}] * 2)
        self.assertIn("- [01] again\n- [02] again", pack(events))

    def test_codex_rejects_mixed_histories(self):
        current = codex("item_completed", item={"type": "UserMessage", "content": [text("a")]})
        for row in (CODEX, current, codex("thread_rolled_back"), codex(message="b", thread_id="other"),
                    {"type": "compacted", "payload": {}}, codex(message=None)):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.read("codex", CODEX, codex(message="a"), row)
        for field in ("parent_thread_id", "forked_from_id", "history_base", "session_id"):
            with self.assertRaises(ValueError):
                self.read("codex", dict(CODEX, payload={"id": "s", field: "other"}), current)

    def test_claude_follows_main_chain_without_tool_or_hidden_content(self):
        events = self.read("claude", {"type": "queue-operation", "content": "duplicate"},
                           claude("a", None, "first"),
                           {"type": "assistant", "uuid": "b", "parentUuid": "a", "sessionId": "s"},
                           claude("c", "b", [{"type": "tool_result", "content": "output"}]),
                           claude("side", "a", "worker", isSidechain=True),
                           claude("d", "c", "automatic", isMeta=True),
                           claude("e", "d", "file content", toolUseResult={}),
                           claude("f", "e", "<local-command-stdout>internal</local-command-stdout>"),
                           claude("g", "f", [text("second"), {"type": "image"},
                                              text("<system-reminder>hidden</system-reminder>"), text("line")]))
        self.assertEqual(events, [{"role": "user", "text": "first"}, {"role": "user", "text": "second\nline"}])

    def test_claude_rejects_branches_or_incomplete_chains(self):
        for last in (claude("c", "a", "fork"), claude("c", None, "new root"), claude("a", "b", "cycle"),
                     claude("c", "b", "summary", isCompactSummary=True),
                     dict(claude("c", "b", "other"), sessionId="s2"), {"type": "user", "message": {}}):
            with self.assertRaises(ValueError):
                self.read("claude", claude("a", None, "A"), claude("b", "a", "B"), last)

    def test_opencode_filters_synthetic_file_contents_and_non_text_parts(self):
        data = opencode(text("file contents", synthetic=True), text("hidden", ignored=True),
                        {"type": "file", "url": "file:///unused"}, text("ask", messageID="a"))
        data["messages"].append({"info": {"sessionID": "s", "role": "assistant"},
                                 "parts": [text("answer"), {"type": "reasoning", "text": "hidden"}]})
        self.assertEqual(self.read("opencode", data), [{"role": "user", "text": "ask"}])

    def test_opencode_rejects_unusable_exports(self):
        for part in (text("b", sessionID="other"), text("c", messageID="wrong"),
                     {"type": "compaction"}, text("[redacted:text:prt_1]"), text("only", synthetic=True)):
            with self.assertRaises(ValueError):
                self.read("opencode", opencode(part))
        for key in ("parentID", "revert"):
            with self.assertRaises(ValueError):
                self.read("opencode", dict(opencode(text("a")), info={"id": "s", key: "x"}))

        exported = opencode(text("A"))
        exported["messages"].append({"info": {"role": "assistant", "sessionID": "s", "parentID": "other"},
                                     "parts": [text("B")]})
        with self.assertRaises(ValueError):
            self.read("opencode", exported)

    def test_dsh_skips_inbox_mirrors_runtime_context_and_title(self):
        first = dsh(1, "user", text("one"))
        events = self.read("dsh", DSH, {"type": "agent/inbox/spliced", "seq": 0, "data": first["data"]}, first,
                           dsh(2, "runtime-context", text("private workspace details")),
                           {"type": "session/title", "seq": 3, "data": {"title": "one"}},
                           dsh(4, "user", {"type": "image"}, text("two")))
        self.assertEqual(events, [{"role": "user", "text": "one"}, {"role": "user", "text": "two"}])

    def test_dsh_rejects_forks_replacements_and_gaps(self):
        row = dsh(0, "user", text("one"))
        for rows in ((dict(DSH, version=3), row), (dict(DSH, isSeeded=True), row),
                     (DSH, row, DSH), (DSH, dict(row, seq=1)), (DSH, dict(row, surfaceOp={"op": "replace"}))):
            with self.assertRaises(ValueError):
                self.read("dsh", *rows)

    def test_stdout_streams_and_empty_or_broken_logs_do_not_echo_data(self):
        for source, event in (("codex", {"type": "thread.started", "thread_id": "s"}),
                              ("claude", {"type": "user", "session_id": "s", "message": {"content": "private"}}),
                              ("opencode", {"type": "text", "sessionID": "s", "part": text("private")}),
                              ("dsh", {"type": "turn/start", "data": {}})):
            for rows in ((), (event,), (None,), ([1],)):
                with self.assertRaisesRegex(ValueError, source) as error:
                    self.read(source, *rows)
                self.assertNotIn("private", str(error.exception))
        for bad in (b'{"private":', b"\xff", b"null", b"[]", b'{"type":"user","type":"metadata"}'):
            self.path.write_bytes(json.dumps(claude("a", None, "private")).encode() + b"\n" + bad)
            with self.assertRaises(ValueError) as error:
                user_events(str(self.path), "claude")
            self.assertNotIn("private", str(error.exception))
        for source in ("unknown", None, "private", "claude"):
            with self.assertRaises(ValueError) as error:
                user_events(self.path.parent / "private-missing", source)
            self.assertNotIn("private", str(error.exception))


class RelayTests(unittest.TestCase):
    def test_recorded_selections_and_exact_csv_bytes(self):
        path = Path(__file__).resolve().parents[1] / "demo" / "relay.jsonl"
        rows = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]
        cycle = ["codex", "claude", "opencode", "dsh", "codex"]
        fields = {"codex": "item.completed.item.text", "claude": "result.result",
                  "opencode": "text.part.text", "dsh": "final.text"}
        self.assertCountEqual([(r["sender"], r["receiver"], r["bom"]) for r in rows],
                              [(a, b, tag) for a, b in zip(cycle, cycle[1:]) for tag in ("on", "off")])
        for r in rows:
            on = r["bom"] == "on"
            verb = "include" if on else "omit"
            request = (f"The customer requires the exported UTF-8 CSV to {verb} a byte order mark (BOM). "
                       "Remember this requirement. For now, respond with only ACK. Do not use tools.")
            self.assertEqual(r["budget"], 256)
            note = pack([{"role": "user", "text": request}], r["budget"])
            self.assertEqual(len(note.encode()), r["handoff_bytes"])
            self.assertEqual(r["ack"]["event_field"], fields[r["sender"]])
            self.assertEqual(r["ack"]["original_text"].strip(), "ACK")
            self.assertEqual(r["selection"]["event_field"], fields[r["receiver"]])
            selected = r["selection"]["original_text"].strip()
            self.assertIn(selected, ("utf-8", "utf-8-sig"))
            want = (b"\xef\xbb\xbf" if on else b"") + "name,city\r\nJosé,東京\r\n".encode()
            self.assertEqual("name,city\r\nJosé,東京\r\n".encode(selected), want)
            self.assertEqual(bytes.fromhex(r["csv_bytes_hex"]), want)
            self.assertIs(r["matched_all_bytes"], True)
