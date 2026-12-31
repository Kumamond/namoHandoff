"""The small part to fork: turn an event stream into a UTF-8 handoff."""
from .context import transcript
from .model import SUMMARY

POLICIES = ("tail", "summary", "structured", "full")


def clip(text, limit, *, tail=False):
    data = text.encode("utf-8")
    return (data[-limit:] if tail else data[:limit]).decode("utf-8", errors="ignore")


def pack(events, max_bytes=4096, policy="structured", model=None):
    if max_bytes <= 0:
        raise ValueError("Budget must be positive")
    history = transcript(events)
    if policy == "full":  # An uncapped reference, deliberately outside the comparison budget.
        return history
    if policy == "tail":
        return clip(history, max_bytes, tail=True)
    if policy == "summary":
        instruction = (f"Summarize this coding session for a new developer who will finish the task. "
                       f"Preserve important decisions and requirements. Plain text, at most {max_bytes} "
                       f"UTF-8 bytes. Return the summary field.\n\n")
        return clip(model(instruction + history, SUMMARY)["summary"], max_bytes)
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
            name, line = "Checks", text.splitlines()[-1]
        else:
            continue
        sections[name].append(f"- [{i:02d}] {line}")
    out = "# Handoff"
    for title, lines in sections.items():
        if not lines:
            continue
        prefix = f"\n\n## {title}\n"
        accepted = []
        for line in lines:
            block = prefix + "\n".join([line, *accepted])
            if len((out + block).encode()) > max_bytes:
                if not accepted:
                    return clip(out + block, max_bytes)
                break
            accepted.insert(0, line)
        out += prefix + "\n".join(accepted)
    return clip(out + "\n", max_bytes)
