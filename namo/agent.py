"""Tiny coding loop. Only an in-memory copy of the three fixture files is visible."""
from .context import message, prompt
from .stockroom import START, check_export, check_merge, load

MAX_STEPS = 6


def session(model, files, packet=None, trust=False, notify=lambda line: None, note=None):
    stage_a = packet is None
    target = "catalog.py" if stage_a else "exporter.py"
    check = check_merge if stage_a else check_export
    events = [message("user", START)] if stage_a else []
    if stage_a and note:
        events.append(message("user", note))
    result = {"events": events, "calls": model.calls, "status": "limit"}
    for step in range(MAX_STEPS):
        request = prompt(files, target, events, packet)
        if not step:
            result["first_request"] = request
        action = model(request)
        tool, path, text = (action[k] for k in ("tool", "path", "text"))
        if tool == "ask":
            events.append(message("ask", text))
            result["status"] = "ask"
            notify(f"ask · {text}")
            break
        if tool == "read" and path in files:
            events.append(message("read", path + "\n" + files[path], path=path))
            notify("read  " + path)
        elif tool == "search" and text:
            hits = [f"{f}:{i} {s}" for f, body in files.items()
                    for i, s in enumerate(body.splitlines(), 1) if text in s]
            events.append(message("search", text + "\n" + "\n".join(hits)[:2000], query=text))
            notify("search  " + text[:100])
        elif tool == "write" and path == target and len(text.encode()) <= 12000:
            files[path] = text
            events.append(message("write", path + "\n" + text, path=path))
            notify(f"write {path}  ·  {len(text.encode())} B")
            try:
                log = check(files, trust)
            except (ValueError, TypeError) as exc:
                events.append(message("test", f"FAIL {str(exc)[:1200]}", passed=False))
                notify("test  failed · retry")
                continue
            events.append(message("test", log, passed=True))
            notify("test  " + log.splitlines()[-1])
            result["status"] = "green"
            break
        else:
            events.append(message("error", "Invalid action. Use only the listed files and actions."))
    return result


def start(model, trust=False, notify=lambda line: None, note=None):
    files = load()
    trace = session(model, files, trust=trust, notify=notify, note=note)
    if trace["status"] != "green":
        raise RuntimeError("The first stage did not pass. No checkpoint was produced.")
    return files, trace
