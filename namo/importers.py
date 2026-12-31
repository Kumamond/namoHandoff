"""Read the user text of one explicitly selected, linear CLI session."""
import json
from pathlib import Path


def _expect(valid):
    if not valid:
        raise ValueError


# Reserved CLI prefixes at the start of a Claude text block.
_CLAUDE_GENERATED = (
    "<local-command-stdout>", "<local-command-stderr>", "<local-command-caveat>",
    "<command-name>", "<command-message>", "<command-args>", "<session-start-hook>",
    "<task-notification>", "<system-reminder>", "<teammate-message>", "<tick>", "<goal>",
    "<ide_opened_file>", "<ide_selection>", "[Request interrupted by user",
)


def _blocks(parts, source):
    _expect(isinstance(parts, list) and parts)
    texts = []
    for part in parts:
        if part["type"] != "text" or part.get("synthetic") or part.get("ignored"):
            continue
        text = part["text"]
        _expect(isinstance(text, str))
        if source == "claude" and text.lstrip().startswith(_CLAUDE_GENERATED):
            continue
        if source == "opencode":
            _expect(not text.startswith("[redacted:text:"))
        texts.append(text)
    separator = "" if source == "codex" else "\n"
    return separator.join(texts) if texts else None


def _codex(rows):
    first = next(rows, {})
    meta = first["payload"]
    sid = meta["id"]
    _expect(first["type"] == "session_meta" and sid.strip() and meta.get("session_id", sid) == sid)
    _expect(not (meta.get("forked_from_id") or meta.get("parent_thread_id") or meta.get("history_base")))
    _expect(not isinstance(meta.get("source"), dict) and meta.get("thread_source", "user") == "user")
    kinds = set()
    for row in rows:
        kind, data = row["type"], row["payload"]
        _expect(kind in ("event_msg", "response_item", "turn_context", "world_state", "token_usage_record"))
        _expect(data.get("thread_id", sid) == sid)
        if kind != "event_msg":
            continue  # response_item can contain internal context with role=user.
        event = data["type"]
        _expect(event not in ("thread_rolled_back", "context_compacted"))
        if event == "user_message":
            _expect(isinstance(data["message"], str))
            kinds.add(event)
            yield data["message"]
        elif event == "item_completed":
            item = data["item"]
            _expect(item["type"] != "ContextCompaction")
            if item["type"] == "UserMessage":
                kinds.add(event)
                yield _blocks(item["content"], "codex")
    _expect(len(kinds) <= 1)  # Avoid counting two encodings of the same input.


def _claude(rows):
    sessions, seen, last = set(), set(), None
    for row in rows:
        kind = row["type"]
        _expect("session_id" not in row and kind.strip())
        _expect(not row.get("isCompactSummary") and row.get("subtype") != "compact_boundary")
        if "sessionId" in row:
            sessions.add(row["sessionId"])
            _expect(len(sessions) == 1)
        if row.get("isSidechain") or row.get("teamName"):
            continue
        if "parentUuid" in row:
            _expect(row["parentUuid"] == last and row["uuid"].strip() and row["uuid"] not in seen)
            last = row["uuid"]
            seen.add(last)
        if kind != "user" or row.get("isMeta") or row.get("isSynthetic"):
            continue
        if "toolUseResult" in row or "sourceToolAssistantUUID" in row or row.get("isVisibleInTranscriptOnly"):
            continue
        msg = row["message"]
        _expect(row["sessionId"].strip() and "parentUuid" in row and msg["role"] == "user")
        content = msg["content"]
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        yield _blocks(content, "claude")


def _opencode(data):
    header = data["info"]
    sid = header["id"]
    _expect(sid.strip() and not header.get("revert") and not header.get("parentID"))
    last_user = None
    for row in data["messages"]:
        info, parts = row["info"], row["parts"]
        _expect(info["sessionID"] == sid and info["role"] in ("user", "assistant"))
        for part in parts:
            _expect(part.get("sessionID", sid) == sid and part["type"] != "compaction")
            _expect("messageID" not in part or part["messageID"] == info["id"])
        if info["role"] == "user":
            last_user = info.get("id")
            if not info.get("synthetic"):
                yield _blocks(parts, "opencode")
        elif "parentID" in info:
            _expect(last_user and info["parentID"] == last_user)


def _dsh(rows):
    header = next(rows, {})
    _expect(header["type"] == "session" and header["version"] == 4 and header["id"].strip())
    _expect(not header.get("isSeeded") and not header.get("delegationDepth"))
    for index, row in enumerate(rows):
        kind, data = row["type"], row["data"]
        _expect(type(row["seq"]) is int and row["seq"] == index)
        _expect(kind != "session" and not kind.startswith("compaction/"))
        if "surfaceOp" in row or kind == "user/message":
            _expect(row["surfaceOp"] == "append")
        if kind == "session/end-seed":
            _expect(not data.get("inherited"))
        if kind == "user/message" and data["role"] == "user" and data["source"]["kind"] == "user":
            yield _blocks(data["content"], "dsh")


def _object(pairs):
    obj = dict(pairs)
    _expect(len(obj) == len(pairs))  # Conflicting duplicate JSON keys are ambiguous.
    return obj


def user_events(path, source):
    """Return ordinary namo events in the order of accepted user messages."""
    formats = {"codex": (_codex, "rollout JSONL"), "claude": (_claude, "project JSONL"),
               "opencode": (_opencode, "export JSON"), "dsh": (_dsh, "decompressed v4 JSONL")}
    if not isinstance(source, str) or source not in formats:
        raise ValueError("Choose codex, claude, opencode or dsh")
    reader, label = formats[source]
    try:
        path = Path(path)
        _expect(path.is_file())
        with path.open(encoding="utf-8-sig") as file:
            if source == "opencode":
                rows = json.load(file, object_pairs_hook=_object)
            else:
                rows = (json.loads(line, object_pairs_hook=_object) for line in file if line.strip())
            events = [{"role": "user", "text": text} for text in reader(rows) if text is not None]
            _expect(events and all(e["text"].strip().encode("utf-8") for e in events))
            return events
    except (ValueError, KeyError, AttributeError, RecursionError, OSError, TypeError):
        raise ValueError(f"Expected one linear {source} session ({label}) "
                         "with user text. See docs/cli-formats.md.") from None
