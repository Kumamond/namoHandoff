"""One schema-constrained reply per call. The model cannot run the tools itself."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def schema(**fields):
    props = {k: {"type": "string", **({"enum": v} if v else {})} for k, v in fields.items()}
    return {"type": "object", "properties": props, "required": list(props),
            "additionalProperties": False}


ACTION = schema(tool=["read", "search", "write", "ask"], path=None, text=None)
SUMMARY = schema(summary=None)


class Codex:
    def __init__(self, model=None):
        self.model = model or os.environ.get("NAMO_MODEL")
        self.calls = []

    def __call__(self, request, shape=ACTION):
        binary = shutil.which("codex")
        if not binary:
            raise RuntimeError("Install the Codex CLI and sign in, or try 'python3 -m namo replay'.")
        env = os.environ.copy()
        if sys.platform == "darwin":
            for scheme, proxy in urllib.request.getproxies().items():
                if scheme in ("http", "https"):
                    env.setdefault(scheme.upper() + "_PROXY", proxy)
        with tempfile.TemporaryDirectory(prefix="namo-model-") as tmp:
            Path(tmp, "schema.json").write_text(json.dumps(shape), encoding="utf-8")
            cmd = [binary, "exec", "--ephemeral", "--ignore-user-config",
                   "--skip-git-repo-check", "-s", "read-only", "--disable", "multi_agent",
                   "--disable", "shell_tool", "-c", 'web_search="disabled"',
                   "-c", 'model_reasoning_effort="low"', "--color", "never", "--json",
                   "--output-schema", "schema.json"]
            if self.model:
                cmd += ["-m", self.model]
            start = time.monotonic()
            p = subprocess.run(cmd + ["-"], input=request, text=True, capture_output=True,
                               cwd=tmp, env=env, timeout=150, check=False)
        reply, usage = None, None
        for line in p.stdout.splitlines():
            event = json.loads(line)
            item = event.get("item", {})
            if event["type"] == "item.completed":
                if item["type"] == "agent_message":
                    reply = json.loads(item["text"])
                # The CLI also emits warnings (including reconnects) as error items.
                elif item["type"] not in ("reasoning", "error"):
                    raise RuntimeError(f"Unexpected CLI item {item['type']}. Discarding this response.")
            if event["type"] == "turn.completed":
                usage = event["usage"]
        if p.returncode or reply is None or usage is None:
            raise RuntimeError("No valid Codex response. Check 'codex login status', network and model. "
                               + p.stderr[-240:].strip())
        self.calls.append({"input": usage["input_tokens"], "cached": usage.get("cached_input_tokens", 0),
                           "output": usage["output_tokens"], "seconds": round(time.monotonic() - start, 2)})
        return reply
