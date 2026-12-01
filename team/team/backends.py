"""How each kind of worker is started and how its output is read.

model argument -> backend:
    haiku | sonnet | opus | fable | claude-...   Claude Code headless (stream-json: live activity, cost, resumable)
    gemini[:model]                                Gemini CLI
    codex[:model]                                 Codex CLI
    opencode:<provider/model>                     opencode (free models, Ollama cloud)
    ollama:<model>                                Ollama: a cloud model runs in opencode, a local one in lagent
    lagent:<local ollama model>                   lagent (the local-model harness)
    copilot[:model]                               Copilot CLI
    mock                                          no model at all: a scripted worker for demos and tests
"""
import json
import os
import re
import shutil
import sys
import time

LAGENT = os.path.join(os.environ.get("LAGENT_HOME") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "local-llm-2026-10-28", "lagent"), "lagent.py")
# Thinking level of every worker except Codex, which always runs at low (user, 2026-11-12). Gemini CLI has no switch.
EFFORT = os.environ.get("TEAM_EFFORT", "medium")
CLAUDE = os.path.expanduser(r"~\.local\bin\claude.exe") if os.name == "nt" else "claude"


def backend_of(model):
    head = model.split(":", 1)[0].lower()
    if head in ("gemini", "codex", "opencode", "copilot", "mock", "lagent"):
        return head
    if head == "ollama":  # cloud models have the size to drive opencode's tools; local ones need lagent's guard rails
        return "opencode" if "cloud" in model.lower() else "lagent"
    return "claude"


def family(model):
    """Short family name the UI colours by."""
    m = model.lower()
    for key in ("haiku", "sonnet", "opus", "fable", "gemini", "codex", "gpt", "copilot", "mock",
                "gemma", "nemotron", "qwen", "llama", "deepseek", "glm", "kimi", "grok", "ornith", "hermes"):
        if key in m:
            return "codex" if key == "gpt" else key
    return backend_of(model)


def _exe(name):
    return shutil.which(name + ".cmd") or shutil.which(name) or name


def _hook_settings():
    """--settings JSON: after every tool call the worker gets its new team messages (team.py _hook)."""
    team = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "team.py")
    cmd = f'"{sys.executable}" "{team}" _hook'
    return json.dumps({"hooks": {"PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": cmd, "timeout": 20}]}]}})


def command(agent, system_file, brief_file, resume=False):
    """(argv, stdin text or None). Claude gets the system prompt as a file and the task on stdin; the other
    CLIs get one short instruction that points at the brief file, so no long text crosses a command line."""
    model = agent["model"]
    kind = agent["backend"]
    sub = model.split(":", 1)[1] if ":" in model else None
    pointer = f"Read the file {brief_file} and do what it says. It holds your role, the team commands and your task."
    if kind == "claude":
        argv = [CLAUDE, "-p", "--model", model.split("@", 1)[0], "--effort", EFFORT, "--output-format", "stream-json", "--verbose",
                "--system-prompt-file", system_file, "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
                "--setting-sources", "", "--disable-slash-commands", "--settings", _hook_settings()]
        if agent["tools"] == "read":
            argv += ["--tools", "Bash,Read,Grep,Glob", "--allowedTools", "Bash(python:*)", "Read", "Grep", "Glob"]
        else:
            argv += ["--tools", "Bash,Read,Write,Edit,Grep,Glob", "--dangerously-skip-permissions"]
        if agent.get("budget"):
            argv += ["--max-budget-usd", str(agent["budget"])]
        if resume and agent.get("session"):
            argv += ["--resume", agent["session"]]
        return argv, None  # the runner writes the task to stdin
    if kind == "gemini":
        # the brief lives outside the agent's folder: without --include-directories Gemini refuses to read it
        return [_exe("gemini"), "-y", "--skip-trust", "--include-directories", os.path.dirname(brief_file),
                *(["-m", sub] if sub else []), "-p", pointer], ""
    if kind == "codex":
        return [_exe("codex"), "exec", *(["-m", sub] if sub else []), "-c", "model_reasoning_effort=low",
                "--skip-git-repo-check", "--dangerously-bypass-approvals-and-sandbox", pointer], ""
    if kind == "opencode":
        if model.lower().startswith("ollama:"):
            sub = "ollama/" + sub
        # provider/model#variant; a model without that variant refuses to start, and most of opencode's models
        # (big-pickle, the free ones, Ollama cloud) have none. No variant is added (user, 2026-11-25): the model
        # runs at its default unless the caller wrote one (`provider/model#high`) or TEAM_OPENCODE_EFFORT names it.
        variant = os.environ.get("TEAM_OPENCODE_EFFORT", "")
        if sub and "#" not in sub and variant:
            sub += "#" + variant
        return [_exe("opencode"), "run", *(["-m", sub] if sub else []), pointer], ""
    if kind == "lagent":
        if not os.path.isfile(LAGENT):
            raise FileNotFoundError(f"lagent.py not found at {LAGENT} (set LAGENT_HOME)")
        return [sys.executable, LAGENT, "-m", sub or os.environ.get("LAGENT_MODEL", "qwen3.8:27b-32k"), "-C", agent["cwd"],
                "--log", os.path.join(os.path.dirname(brief_file), "lagent.log"), pointer], ""
    if kind == "copilot":
        # No reasoning effort by default (user, 2026-11-25): Copilot's "auto" model and others refuse the option
        # ("does not support reasoning effort configuration"). TEAM_COPILOT_EFFORT sets one for a model that takes it.
        effort = os.environ.get("TEAM_COPILOT_EFFORT", "")
        return [_exe("copilot"), *(["--model", sub] if sub else []), *(["--reasoning-effort", effort] if effort else []),
                "--allow-all-tools", "-p", pointer], ""
    raise ValueError(f"unknown backend {kind}")


LIMIT = re.compile(r"usage limit|rate.?limit|quota|limit reached|hit your limit|out of credits|insufficient credit|"
                   r"credit balance|usage credits|add credits|too many requests|\b503\b|service unavailable|\b429\b|budget|overloaded|resource.?exhausted|exceeded your", re.I)
RETRYING = re.compile(r"status: ?(429|503)|RESOURCE_EXHAUSTED|UNAVAILABLE|usage credits|quota exceeded|rate.?limit", re.I)
BUDGET = re.compile(r"max.?budget|budget", re.I)


def exhaustion(text, now=None):
    """None when the text is not about a limit; else (reason, epoch when the worker can come back or None).

    The return time is read from the CLI's own words: a unix time, "in 2h 30m", "resets 3pm", "resets at 15:30".
    A spent --budget has no return time: only the boss can give more.
    """
    text = text or ""
    hit = LIMIT.search(text)
    if not hit:
        return None
    now = now or time.time()
    line = next((l.strip() for l in text.splitlines() if LIMIT.search(l)), hit.group(0))
    reason = short(line, 160)
    if BUDGET.search(hit.group(0)) and not re.search(r"reset|try again|retry", text, re.I):
        return reason + " (orçamento do agente gasto)", None
    m = re.search(r"(?:limit|reset\w*|retry\w*)[^0-9]{0,20}\|?(1[6-9]\d{8})\b", text)
    if m:
        return reason, float(m.group(1))
    for m in re.finditer(r"(?:in|after|em)\s+(?:(\d+)\s*(?:d|days?|dias?)\s*)?(?:(\d+)\s*(?:h|hours?|hrs?|horas?)\s*)?(?:(\d+)\s*(?:m|min\w*)\s*)?(?:(\d+)\s*(?:s|sec\w*|seg\w*))?\b", text, re.I):
        if any(m.groups()):
            d, h, mi, sec = (int(g or 0) for g in m.groups())
            return reason, now + d * 86400 + h * 3600 + mi * 60 + sec
    m = re.search(r"(?:reset\w*|again|available|volta)\D{0,25}?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text, re.I)
    if m:
        hour, minute, half = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
        if half == "pm" and hour < 12:
            hour += 12
        if half == "am" and hour == 12:
            hour = 0
        if hour < 24 and minute < 60:
            lt = time.localtime(now)
            back = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hour, minute, 0, 0, 0, -1))
            return reason, back if back > now else back + 86400
    return reason, None


def short(text, n=70):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + "…"


def claude_event(line):
    """One stream-json line -> dict with any of: session, activity, usage (final), result, error."""
    try:
        ev = json.loads(line)
    except ValueError:
        return {}
    out = {}
    kind = ev.get("type")
    if ev.get("session_id"):
        out["session"] = ev["session_id"]
    if kind == "assistant":
        for block in (ev.get("message") or {}).get("content") or []:
            if block.get("type") == "tool_use":
                inp = block.get("input") or {}
                detail = inp.get("command") or inp.get("file_path") or inp.get("pattern") or inp.get("path") or ""
                out["activity"] = short(f"{block.get('name')}: {detail}")
            elif block.get("type") == "text" and block.get("text", "").strip():
                out["activity"] = short("✎ " + block["text"])
            elif block.get("type") == "thinking":
                out["activity"] = "pensando…"
    elif kind == "result":
        usage = ev.get("usage") or {}
        out["usage"] = {
            "cost": ev.get("total_cost_usd") or 0.0,
            "in_tok": (usage.get("input_tokens") or 0) + (usage.get("cache_read_input_tokens") or 0)
            + (usage.get("cache_creation_input_tokens") or 0),
            "out_tok": usage.get("output_tokens") or 0,
            "turns": ev.get("num_turns") or 0,
        }
        out["result"] = ev.get("result") or ev.get("subtype") or ""
        out["subtype"] = ev.get("subtype") or ""
        out["error"] = bool(ev.get("is_error"))
    return out
