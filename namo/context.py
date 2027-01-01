"""The complete application-level input to a fresh model turn."""
import json

RULES = """You are a coding agent for a tiny Python repository. Use only the files and
messages below. Select ONE action as JSON. Do not call external tools.
read: path is a listed filename. search: text is a literal string.
write: path is the editable file, text its complete new contents (no fences).
Writing runs public tests automatically. A pass ends this stage. On a failure
you can repair the file. ask: put a clarification question in text if blocked.
Use empty strings for unused fields. Trust user requirements over defaults.
If you have enough information, write the solution now."""


def message(role, text, **data):
    return {"role": role, "text": text, **data}


def transcript(events):
    return "\n\n".join(f"[{i:02d} {e['role']}] {e['text']}" for i, e in enumerate(events, 1))


def prompt(files, target, events, packet=None, guidance="", *, rules=RULES):
    # No task ID, benchmark conditions, other trials, grading data or session handles.
    visible = {name: files[name] for name in ("SPEC.md", target)}
    pieces = [rules, f"Files: {', '.join(sorted(files))}. Editable: {target}",
              "Open files:\n" + json.dumps(visible, ensure_ascii=False, indent=2)]
    if guidance:
        pieces.insert(1, guidance)
    if packet is not None:
        pieces.append("HANDOFF.md\n" + packet)
    if events:
        pieces.append("Current session:\n" + transcript(events))
    return "\n\n".join(pieces)
