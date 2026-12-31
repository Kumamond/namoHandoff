"""The small part to fork: turn an event stream into a UTF-8 handoff."""
from .context import transcript
from .model import SUMMARY

ORIGINAL = ("tail", "summary", "structured", "full")
POLICIES = (*ORIGINAL, "users")


def clip(text, limit, *, tail=False):
    if limit <= 0:
        return ""
    data = text.encode("utf-8")
    return (data[-limit:] if tail else data[:limit]).decode("utf-8", errors="ignore")


class InvalidLog(ValueError):
    """A parsed event log does not match the expected JSON schema."""


def validate(events, max_bytes=4096):
    if max_bytes <= 0:
        raise ValueError("Budget must be positive")
    if not isinstance(events, list):
        raise InvalidLog("Expected a JSON list of events, e.g. demo/events.json")
    for i, event in enumerate(events, 1):
        fields = ["role", "text"]
        if isinstance(event, dict) and event.get("role") == "write":
            fields.append("path")
        for key in fields:
            if not isinstance(event, dict) or not isinstance(event.get(key), str):
                raise InvalidLog(f"Event #{i} needs a string '{key}'")
            if not event[key].strip() and (key != "text" or event["role"] in ("user", "test")):
                raise InvalidLog(f"Event #{i} has empty '{key}'")


def pack(events, max_bytes=4096, policy="structured", model=None):
    if policy == "structured":
        return structured(events, max_bytes)[0]
    validate(events, max_bytes)
    if policy == "full":  # An uncapped reference, deliberately outside the comparison budget.
        return transcript(events)
    if policy == "tail":
        return clip(transcript(events), max_bytes, tail=True)
    if policy == "users":
        text = "\n".join(e["text"] for e in events if e["role"] == "user")
        return clip(text, max_bytes, tail=True)
    if policy == "summary":
        if model is None:
            raise ValueError("The summary policy needs a model")
        instruction = (f"Summarize this coding session for a new developer who will finish the task. "
                       f"Preserve important decisions and requirements. Plain text, at most {max_bytes} "
                       f"UTF-8 bytes. Return the summary field.\n\n")
        return clip(model(instruction + transcript(events), SUMMARY)["summary"], max_bytes)
    raise ValueError(f"Unknown policy: {policy}")


def structured(events, max_bytes=4096):
    """Return the note and the minimum budget that keeps each user event."""
    validate(events, max_bytes)
    sections = {"User requests": [], "Changes": [], "Checks": []}
    for i, event in reversed(list(enumerate(events, 1))):
        role, text = event["role"], event["text"]
        if role == "user":
            name, line = "User requests", text
        elif role == "write":
            name, line = "Changes", f"Updated {event['path']}"
        elif role == "test":
            name, line = "Checks", text.rstrip().splitlines()[-1]
        else:
            continue
        sections[name].append((i, f"\n- [{i:02d}] {line}"))
    out = "# Handoff"
    needs = {}
    for title, lines in sections.items():
        if not lines:
            continue
        prefix = f"\n\n## {title}"
        size = len((out + prefix).encode())
        accepted = []
        for i, line in lines:  # Count whole entries, newest first. Never skip a newer one.
            size += len(line.encode())
            if title == "User requests":
                needs[i] = size
            if size <= max_bytes:
                accepted.append(line)
        if accepted:
            out += prefix + "".join(reversed(accepted))
        elif title == "User requests":
            return "", needs
    if out == "# Handoff":
        return "", needs
    return out + ("\n" if len(out.encode()) < max_bytes else ""), needs
