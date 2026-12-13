"""Ask Claude through the local `claude` command, on the user's own subscription.

The model gets no tools, no settings and no memory: it sees the prompt and the PDF, nothing else.
A PDF is untrusted input, so it must never be able to trigger an action.
"""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import time

from . import project


class EngineError(Exception):
    pass


class LimitReached(EngineError):
    """The subscription's usage limit is used up for now. Progress is kept; run again later."""

    def __init__(self, detail, window=None, resets_at=None):
        super().__init__(detail)
        self.window, self.resets_at = window, resets_at  # "five_hour" or "seven_day", seconds since 1970


def remember(limits):
    """Keep the last usage Claude reported, so the app can show how much is left."""
    windows = next((l["unifiedWindows"] for l in reversed(limits) if l.get("unifiedWindows")), None)
    if windows:
        project.write_json(project.PROJECTS / "usage.json", {"when": time.time(), "windows": windows})


def last_usage():
    """{used, resets_at, when} of the current 5-hour window, or None if it has renewed or nothing is known."""
    saved = project.read_json(project.PROJECTS / "usage.json") or {}
    w = saved.get("windows", {}).get("five_hour") or {}
    if (w.get("resetsAt") or 0) <= time.time() or w.get("utilization") is None:
        return None
    return {"used": round(w["utilization"] * 100), "resets_at": w["resetsAt"], "when": saved["when"]}


def reset_time(limits):
    """(window, time) of the limit that was hit. Of several, the one that ends last."""
    hit = []
    for l in limits:
        windows = l.get("unifiedWindows") or {}
        hit += [(w.get("resetsAt") or 0, name) for name, w in windows.items() if w.get("status") == "rejected"]
        if l.get("status") == "rejected" and l.get("resetsAt"):
            hit.append((l["resetsAt"], l.get("rateLimitType")))
    at, name = max(hit, default=(None, None), key=lambda h: h[0])
    return name, at or None


def document(pdf):
    """The bytes of a PDF as content for a request."""
    return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(pdf).decode()}}


def ask(prompt, schema, system, model="opus", effort="medium", pdf=None, timeout=1200):
    """Return (answer matching schema, usage record).

    prompt: text, or a list of content. pdf: a path or the bytes of a PDF.
    """
    exe = shutil.which("claude")
    if not exe:
        raise EngineError("The `claude` command is not installed or not on PATH.")
    content = []
    if pdf:
        content.append(document(pdf if isinstance(pdf, bytes) else pdf.read_bytes()))
    content += prompt if isinstance(prompt, list) else [{"type": "text", "text": prompt}]
    message = json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"
    # a clean environment: no link to a surrounding session, and no API key that would be billed
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("CLAUDE", "ANTHROPIC")) or k == "CLAUDE_CONFIG_DIR"}
    cmd = [exe, "-p", "--safe-mode", "--tools", "", "--strict-mcp-config", "--no-session-persistence",
           "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           "--model", model, "--effort", effort, "--system-prompt", system, "--json-schema", json.dumps(schema)]
    start = time.time()
    with tempfile.TemporaryDirectory() as empty:
        try:
            run = subprocess.run(cmd, input=message, capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", cwd=empty, env=env, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise EngineError(f"No answer within {timeout} seconds.")
    events = []
    for line in run.stdout.splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            pass
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    limits = [e["rate_limit_info"] for e in events if e.get("type") == "rate_limit_event" and e.get("rate_limit_info")]
    remember(limits)
    if not result or result.get("is_error") or result.get("structured_output") is None:
        detail = str((result or {}).get("result") or (result or {}).get("subtype") or run.stderr.strip()[-500:]
                     or f"exit code {run.returncode}")
        if any(l.get("status") == "rejected" for l in limits) or "limit" in detail.lower() and "reset" in detail.lower():
            raise LimitReached(detail, *reset_time(limits))
        raise EngineError(detail)
    usage = result.get("usage") or {}
    return result["structured_output"], {
        "model": list((result.get("modelUsage") or {model: 0})), "effort": effort,
        "seconds": round(time.time() - start, 1), "turns": result.get("num_turns"),
        "input_tokens": usage.get("input_tokens"), "cache_write": usage.get("cache_creation_input_tokens"),
        "cache_read": usage.get("cache_read_input_tokens"), "output_tokens": usage.get("output_tokens"),
        "api_price_usd": result.get("total_cost_usd"),  # what the API would have cost; not charged on a subscription
        "limits": limits}
