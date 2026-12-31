"""The small part to fork: turn an event stream into a UTF-8 handoff."""
from .context import transcript
from .model import SUMMARY

POLICIES = ("tail", "summary", "structured", "full")


def clip(text, limit, *, tail=False):
    data = text.encode("utf-8")
    return (data[-limit:] if tail else data[:limit]).decode("utf-8", errors="ignore")


def validate(events):
    if not isinstance(events, list):
        raise ValueError("Expected a JSON list of events, e.g. demo/events.json")
    for i, event in enumerate(events, 1):
        fields = ["role", "text"]
        if isinstance(event, dict) and event.get("role") == "write":
            fields.append("path")
        for key in fields:
            if not isinstance(event, dict) or not isinstance(event.get(key), str):
                raise ValueError(f"Event #{i} needs a string '{key}'")
            if not event[key].strip() and (key != "text" or event["role"] in ("user", "test")):
                raise ValueError(f"Event #{i} has empty '{key}'")


def pack(events, max_bytes=4096, policy="structured", model=None):
    if max_bytes <= 0:
        raise ValueError("Budget must be positive")
    validate(events)
    if policy == "full":  # An uncapped reference, deliberately outside the comparison budget.
        return transcript(events)
    if policy == "tail":
        return clip(transcript(events), max_bytes, tail=True)
    if policy == "summary":
        if model is None:
            raise ValueError("The summary policy needs a model")
        instruction = (f"Summarize this coding session for a new developer who will finish the task. "
                       f"Preserve important decisions and requirements. Plain text, at most {max_bytes} "
                       f"UTF-8 bytes. Return the summary field.\n\n")
        return clip(model(instruction + transcript(events), SUMMARY)["summary"], max_bytes)
    if policy != "structured":
        raise ValueError(f"Unknown policy: {policy}")

    # Store evidence, not a generated guess. Recent instructions get priority
    # when space runs out. Within each section restore chronological order.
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
        sections[name].append(f"- [{i:02d}] {line}")
    out = "# Handoff"
    for title, lines in sections.items():
        if not lines:
            continue
        prefix = f"\n\n## {title}\n"
        accepted = []
        remaining = max_bytes - len((out + prefix).encode())
        for line in lines:
            # A cut-off request could change its meaning. Keep whole entries only.
            remaining -= len(line.encode()) + bool(accepted)
            if remaining < 0:
                if not accepted and title == "User requests":
                    return ""
                break
            accepted.append(line)
        if accepted:
            out += prefix + "\n".join(reversed(accepted))
    if out == "# Handoff":
        return ""
    return out + ("\n" if len(out.encode()) < max_bytes else "")
