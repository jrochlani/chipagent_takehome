"""The ONE place Atlas calls an AI model:  ask(prompt) -> str.

Every call saves its raw input and raw output to results/rv_timer/ai_logs/ (plan rule 5), so any
AI claim can be traced back to exactly what was sent and what came back.

Backends (chosen automatically):
  - ANTHROPIC_API_KEY set  -> the Anthropic Messages API over HTTPS (no extra package needed).
                              NOT exercised on the development machine, which has no API key.
  - otherwise              -> Claude Code headless mode, `claude -p`, through subprocess.

What gets sent: only the prompt text you pass in. For `claude -p` the call is made from an empty
temporary folder with tools, MCP servers, slash commands, settings and session saving all turned
off, so no project files, notes or settings ride along. Atlas prompts must contain spec text only.

Environment overrides: ATLAS_MODEL (model name; default = the backend's default),
ATLAS_AI_TIMEOUT (seconds, default 600).
"""
import json
import os
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from atlas.ingest.common import REPO_ROOT

AI_LOGS = REPO_ROOT / "results" / "rv_timer" / "ai_logs"
SYSTEM = "You are a precise hardware verification assistant. Follow the user's formatting instructions exactly."
API_MODEL_DEFAULT = "claude-sonnet-5-5"


class AIError(RuntimeError):
    pass


def _claude_cli(prompt, model, timeout):
    cmd = ["claude", "-p", prompt, "--output-format", "json", "--tools", "",
           "--disable-slash-commands", "--no-session-persistence", "--strict-mcp-config",
           "--setting-sources", "", "--system-prompt", SYSTEM]
    if model:
        cmd += ["--model", model]
    with tempfile.TemporaryDirectory() as empty_dir:          # nothing of ours is visible from here
        proc = subprocess.run(cmd, cwd=empty_dir, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise AIError(f"claude -p failed (exit {proc.returncode}): {proc.stderr.strip()[:500] or proc.stdout.strip()[:500]}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise AIError(f"claude -p did not return JSON: {e}: {proc.stdout[:300]!r}")
    if data.get("is_error"):
        raise AIError(f"claude -p reported an error: {data.get('result')!r}")
    meta = {"models": sorted(data.get("modelUsage", {})), "usage": data.get("usage"),
            "cost_usd": data.get("total_cost_usd"), "stop_reason": data.get("stop_reason")}
    return data["result"], meta


def _anthropic_api(prompt, model, timeout):
    model = model or API_MODEL_DEFAULT
    body = json.dumps({"model": model, "max_tokens": 16000, "system": SYSTEM,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, method="POST",
                                 headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"],
                                          "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except Exception as e:
        raise AIError(f"Anthropic API call failed: {e}")
    text = "".join(b.get("text", "") for b in data.get("content", []))
    return text, {"models": [data.get("model", model)], "usage": data.get("usage"),
                  "stop_reason": data.get("stop_reason")}


def _next_log_path(purpose, log_dir):
    log_dir.mkdir(parents=True, exist_ok=True)
    n = 1 + sum(1 for _ in log_dir.glob("[0-9][0-9][0-9]_*.json"))
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in purpose) or "call"
    return log_dir / f"{n:03d}_{safe}.json"


def ask(prompt, purpose="call", log_dir=AI_LOGS):
    """Send `prompt` to the AI, save the raw exchange to the log folder, return the reply text.

    `purpose` is a short label for the log file name (for example "extract_rules_README.md").
    The log is written even when the call fails, so a failure leaves evidence.
    """
    model = os.environ.get("ATLAS_MODEL") or None
    timeout = int(os.environ.get("ATLAS_AI_TIMEOUT", "600"))
    backend = "anthropic_api" if os.environ.get("ANTHROPIC_API_KEY") else "claude_cli"
    log = {"purpose": purpose, "backend": backend, "model_requested": model, "system": SYSTEM,
           "prompt": prompt, "response": None, "meta": None, "error": None,
           "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    t0 = time.time()
    path = _next_log_path(purpose, log_dir)
    try:
        call = _anthropic_api if backend == "anthropic_api" else _claude_cli
        log["response"], log["meta"] = call(prompt, model, timeout)
        return log["response"]
    except (AIError, subprocess.TimeoutExpired) as e:
        log["error"] = str(e)
        raise AIError(str(e)) from e
    finally:
        log["seconds"] = round(time.time() - t0, 1)
        path.write_text(json.dumps(log, indent=1) + "\n")
