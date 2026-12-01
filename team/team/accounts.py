"""Which Claude account the Claude workers run on, and the rule for the small one (user, 2026-11-17).

The account switcher (~/.claude-accounts, /conta) moves from the main account (e.g. Max) to the secondary one
(e.g. Pro) when the main one runs out. Every Claude worker started after that uses the secondary account.
Rule: on the secondary account at most ONE Claude worker may work, and it must be an opus. Other Claude workers are
stopped (their sessions stay resumable with `ask` once the main account is back). Free helpers (Codex, opencode,
Ollama, Gemini, Copilot) do not use the account and are not touched.

TEAM_SMALL_ACCOUNT names the secondary account (default "secundaria"). runs/keep_on_small.txt may name the agent to
keep; without it the working opus that started first is kept.
"""
import os
import time

from . import store

SMALL = os.environ.get("TEAM_SMALL_ACCOUNT", "secundaria")
MARKER = os.path.join(os.path.expanduser("~"), ".claude", ".accounts", "current")
KEEP_FILE = os.path.join(store.HERE, "runs", "keep_on_small.txt")


def current():
    try:
        return open(MARKER, encoding="utf-8").read().strip() or None
    except OSError:
        return None


def on_small():
    return current() == SMALL


def _working_claude(conn):
    return [a for a in store.agents(conn) if a["backend"] == "claude" and a["status"] in ("working", "queued")]


def refuse_start(conn, name, model, backend):
    """Text of the refusal when starting this worker would break the rule, else None."""
    if backend != "claude" or not on_small():
        return None
    if "opus" not in model.lower():
        return (f"account {SMALL} is active: only ONE opus may run on it (no {model}); "
                "use a free helper (codex, opencode, ollama, gemini, copilot) or wait for the main account")
    others = [a["name"] for a in _working_claude(conn) if a["name"] != name]
    if others:
        return f"account {SMALL} is active: only one opus may run on it and {', '.join(others)} already does"
    return None


def enforce(conn):
    """On the small account stop every working Claude worker but one opus. Returns [(name, model)] stopped."""
    if not on_small():
        return []
    working = _working_claude(conn)
    if not working:
        return []
    keep = None
    try:
        wanted = open(KEEP_FILE, encoding="utf-8").read().strip()
    except OSError:
        wanted = ""
    opus = [a for a in working if "opus" in a["model"].lower()]
    keep = next((a for a in opus if a["name"] == wanted), None) or (min(opus, key=lambda a: a["started"] or 0) if opus else None)
    from . import runner
    stopped = []
    for a in working:
        if keep and a["name"] == keep["name"]:
            continue
        if runner.stop(conn, a["name"]):
            store.update(conn, a["name"], activity=f"parado: conta {SMALL} só permite 1 opus", ended=time.time())
            stopped.append((a["name"], a["model"]))
    return stopped


# --- a Claude worker on another account than the live one (user, 2026-11-24) -------------------------------------
# `--model opus@secundaria`: the worker runs with CLAUDE_CONFIG_DIR set to a folder of its own that holds that
# account's sign-in, copied from the account switcher's slot (~/.claude/.accounts/<name>). The live account, and
# with it the leader's own session, is not touched. A refreshed sign-in is copied back to the slot when the worker
# ends, so the switcher still finds a valid one there.
SLOTS = os.path.join(os.path.expanduser("~"), ".claude", ".accounts")
SIDES = os.path.join(os.path.expanduser("~"), ".claude-side")


def split(model):
    """('opus', 'secundaria') for 'opus@secundaria'; ('opus', None) without an account."""
    name, _, account = model.partition("@")
    return name, (account or None)


def _copy(src, dst):
    tmp = dst + ".tmp"
    with open(src, "rb") as f, open(tmp, "wb") as g:
        g.write(f.read())
    os.replace(tmp, dst)


def side_env(account):
    """Environment for a Claude worker on `account`; {} when that account is the live one anyway."""
    import json
    if not account or current() == account:
        return {}
    slot = os.path.join(SLOTS, account)
    creds = os.path.join(slot, "credentials.json")
    if not os.path.isfile(creds):
        raise FileNotFoundError(f"no saved sign-in for account {account} ({slot})")
    side = os.path.join(SIDES, account)
    os.makedirs(side, exist_ok=True)
    mine = os.path.join(side, ".credentials.json")
    if not os.path.isfile(mine) or os.path.getmtime(creds) > os.path.getmtime(mine):
        _copy(creds, mine)
    config = os.path.join(side, ".claude.json")
    if not os.path.isfile(config):
        try:
            oauth = json.load(open(os.path.join(slot, "oauthAccount.json"), encoding="utf-8"))
        except (OSError, ValueError):
            oauth = {}
        with open(config, "w", encoding="utf-8") as f:
            json.dump({"oauthAccount": oauth, "hasCompletedOnboarding": True}, f)
    return {"CLAUDE_CONFIG_DIR": side}


def side_sync(account):
    """After a worker on `account` ended: its sign-in, if refreshed, goes back to the switcher's slot."""
    if not account or current() == account:
        return
    mine = os.path.join(SIDES, account, ".credentials.json")
    creds = os.path.join(SLOTS, account, "credentials.json")
    try:
        if open(mine, "rb").read() != open(creds, "rb").read():
            _copy(mine, creds)
    except OSError:
        pass
