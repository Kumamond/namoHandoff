"""Run candidate modules in a throwaway directory. The grader stays outside it."""
import json
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

PROFILE = """(version 1)
(deny default)
(allow process-exec sysctl-read mach-lookup file-read-metadata)
(allow file-read* (literal "/") (subpath "/System" "/usr" "/Library/Frameworks"
    "/opt/homebrew" "/Library/Developer/CommandLineTools" "/Applications/Xcode.app"
    "/dev" "/private/etc" (param "ROOT")))"""

DRIVER = """
import base64, json, resource, sys
resource.setrlimit(resource.RLIMIT_CPU, (2, 3))
resource.setrlimit(resource.RLIMIT_FSIZE, (1048576, 1048576))
sys.path.insert(0, ".")
try:
    stage, batches = json.load(sys.stdin)
    if stage == "shortlist":
        from trials import shortlist
    else:
        from catalog import merge
    out = []
    for pages in batches:
        before = json.dumps(pages)
        if stage == "shortlist":
            names = shortlist(pages)
            if before != json.dumps(pages):
                raise ValueError("shortlist modified its input")
            if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                raise TypeError("shortlist must return a list of strings")
            out.append(names)
            continue
        rows = merge(pages)
        if before != json.dumps(pages):
            raise ValueError("merge modified its input")
        if stage == "merge":
            out.append(rows)
        else:
            from exporter import export_csv
            before = json.dumps(rows)
            data = export_csv(rows)
            if before != json.dumps(rows):
                raise ValueError("export_csv modified its input")
            if not isinstance(data, bytes):
                raise TypeError("export_csv must return bytes")
            out.append(base64.b64encode(data).decode())
    print(json.dumps(out))
except (Exception, SystemExit) as exc:
    print(json.dumps({"error": type(exc).__name__, "detail": str(exc)[:600]}))
"""


class CandidateError(ValueError):
    """The candidate failed inside a running interpreter."""
    def __init__(self, kind, detail):
        self.kind = kind
        super().__init__(f"{kind}: {detail}")


def sandbox(trust_code):
    if sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").is_file():
        return "seatbelt"
    if sys.platform == "linux" and shutil.which("bwrap"):
        return "bwrap"
    if not trust_code or sys.platform not in ("darwin", "linux"):
        raise RuntimeError("Execution requires macOS sandbox-exec or Linux bwrap. "
                           "Use --trust-code only in an isolated macOS or Linux environment.")
    return None


def run(files, stage, batches, trust_code=False):
    isolation = sandbox(trust_code)
    with tempfile.TemporaryDirectory(prefix="namo-check-") as tmp:
        root = Path(tmp).resolve()
        modules = ("trials.py",) if stage == "shortlist" else ("catalog.py", "exporter.py")
        for name in modules:
            (root / name).write_text(files[name], encoding="utf-8")
        cmd = [sys.executable, "-I", "-S", "-B", "-c", DRIVER]
        if isolation == "seatbelt":
            cmd = ["/usr/bin/sandbox-exec", "-D", f"ROOT={root}", "-p", PROFILE] + cmd
        elif isolation == "bwrap":
            cmd = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session",
                   "--ro-bind", "/usr", "/usr", "--ro-bind-try", "/lib", "/lib",
                   "--ro-bind-try", "/lib64", "/lib64", "--dev", "/dev", "--proc", "/proc",
                   "--ro-bind", str(root), "/app", "--chdir", "/app"] + cmd
        with tempfile.TemporaryFile() as buf:
            try:
                result = subprocess.run(cmd, cwd=root, env={"LANG": "en_US.UTF-8"},
                                        input=json.dumps([stage, batches]).encode(),
                                        stdout=buf, stderr=buf, timeout=5, check=False)
            except subprocess.TimeoutExpired as exc:
                raise CandidateError("Timeout", "Candidate timed out") from exc
            buf.seek(0)
            raw = buf.read(1048576)
        if len(raw) == 1048576 or result.returncode in (-signal.SIGXCPU, -signal.SIGXFSZ):
            raise CandidateError("Limit", "Candidate exceeded resource limits")
        output = raw.decode("utf-8", "replace")
        if result.returncode:
            raise RuntimeError(output.replace(str(root), ".")[-800:] or f"exit {result.returncode}")
        try:
            data = json.loads(output)
        except ValueError as exc:
            raise CandidateError("InvalidOutput", "Candidate must not print") from exc
        if isinstance(data, dict) and "error" in data:
            raise CandidateError(data["error"], data["detail"].replace(str(root), "."))
        if not isinstance(data, list) or len(data) != len(batches):
            raise CandidateError("InvalidOutput", "Invalid result count")
        return data
