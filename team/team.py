"""team: a lead agent ("boss") starts worker agents, talks to them and collects their reports.

Boss commands
    python team.py spawn [NAME] --model haiku --topic T [--cwd DIR] [--tools full|read] [--budget USD] "task"
    python team.py spawn ... --task-file FILE
    python team.py spawn ... --can-spawn     this agent may start sub-agents of its own (they report to it)
    python team.py grant NAME [--off]        give (or take back) that power to an existing agent; next run/ask uses it
    python team.py status                    one line per agent (no tokens: reads the local database)
    python team.py wait [NAME ...] [--timeout S]   block until they finish, then print reports and messages
    python team.py inbox                     reports and messages to the boss not seen yet
    python team.py feed [--topic T] [-n N]   recent talk
    python team.py send TARGET "text"        TARGET = agent name or #topic
    python team.py ask NAME "text"           give a finished agent a follow-up (Claude workers keep their context)
    python team.py stop NAME|--all
    python team.py log NAME [-n N]           tail of the worker's raw output
    python team.py clear                     forget finished agents and old messages
    python team.py ui [--port 8765] [--no-open]    the office view in the browser (pure local page, no tokens);
                                             spawn and ask open it by themselves (TEAM_NO_UI=1 turns that off)

Models: haiku, sonnet, opus, fable (Claude Code) | gemini[:model] | codex[:model] | copilot[:model] |
        opencode:<provider/model> | ollama:<model> (cloud model -> opencode, local model -> lagent) |
        lagent:<local ollama model> | mock (scripted, free; for demos)

Worker commands (identity comes from TEAM_AGENT, set by the runner): say, tell, read, who.
A worker with the power (--can-spawn / grant) also has spawn, status, wait, ask and stop, limited to its own
sub-agents: free helpers first (Codex, opencode, Ollama cloud, Gemini, Copilot), Claude haiku/sonnet/opus allowed,
fable refused (except leads on topic xseries), at most TEAM_SUB_MAX (3) working at once; sub-agents cannot spawn further.
"""
import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from team import accounts, backends, office, runner, store  # noqa: E402

NAMES = ["Ada", "Bento", "Caju", "Dora", "Enzo", "Flor", "Gil", "Hana", "Iris", "Juca", "Kira", "Leo", "Mel",
         "Nico", "Olga", "Pipa", "Quim", "Rita", "Samu", "Tina", "Ugo", "Vera", "Wally", "Xica", "Yuri", "Zeca"]

for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def me():
    return os.environ.get("TEAM_AGENT") or store.BOSS


def age(seconds):
    seconds = int(seconds)
    return f"{seconds}s" if seconds < 60 else f"{seconds // 60}m{seconds % 60:02d}s" if seconds < 3600 \
        else f"{seconds // 3600}h{seconds % 3600 // 60:02d}m"


def show(messages):
    for m in messages:
        stamp = time.strftime("%H:%M:%S", time.localtime(m["ts"]))
        tag = "REPORT " if m["kind"] == "report" else ""
        print(f"[{stamp}] {tag}{m['sender']} -> {m['target']}: {m['text']}")


def caller():
    """None for the boss; the worker's row otherwise (and only a worker with the power gets past here)."""
    if me() == store.BOSS:
        return None
    row = store.agent(conn_global, me())
    if not row or not row.get("may_spawn"):
        raise SystemExit(f"{me()}: you may not manage agents (ask your lead)")
    return row


def mine(name):
    """A lead may only touch its own sub-agents."""
    row = store.agent(conn_global, name)
    lead = caller()
    if lead and (not row or row.get("lead") != lead["name"]):
        raise SystemExit(f"{name} is not one of your sub-agents")
    return row


def cmd_spawn(conn, a):
    lead = caller()
    if lead:
        # user, 2026-11-24 (usage at 55%): the xseries lead may start free helpers only, no Claude model
        if str(lead.get("topic") or "").lstrip("#") == "xseries" and \
                any(k in a.model.lower() for k in ("fable", "opus", "sonnet", "haiku", "claude")):
            raise SystemExit("spawn: free helpers only on this project (user, 2026-11-24): codex, opencode, ollama, gemini, copilot")
        if "fable" in a.model.lower():
            raise SystemExit("spawn: fable is not allowed for sub-agents (use haiku, sonnet or opus, or a free helper)")
        busy = [c for c in store.children(conn, lead["name"]) if c["status"] in ("working", "queued")]
        if len(busy) >= runner.MAX_SUB:
            raise SystemExit(f"spawn: you already have {len(busy)} sub-agents working (limit {runner.MAX_SUB}); "
                             "wait for one or stop one")
        if a.can_spawn:
            raise SystemExit("spawn: sub-agents cannot start agents of their own")
    task = open(a.task_file, encoding="utf-8").read() if a.task_file else " ".join(a.task)
    name = a.name
    if name and not a.task_file and (" " in name or not a.task):
        task, name = (name + " " + task).strip(), None
    if not task.strip():
        raise SystemExit("spawn: no task given")
    taken = {x["name"] for x in store.agents(conn)}
    if not name:
        name = next((n for n in NAMES if n not in taken), f"Agente{len(taken) + 1}")
    current = store.agent(conn, name)
    if current and current["status"] in ("working", "queued"):
        raise SystemExit(f"spawn: {name} is still working (stop it or pick another name)")
    if lead and current and current.get("lead") != lead["name"]:
        raise SystemExit(f"spawn: the name {name} belongs to another agent; pick another name")
    refusal = accounts.refuse_start(conn, name, a.model, backends.backend_of(a.model))
    if refusal:
        raise SystemExit("spawn: " + refusal)
    cwd = a.cwd or os.getcwd()
    if os.name == "nt" and re.match(r"^/[a-zA-Z](/|$)", cwd):  # Git Bash path /c/... -> C:/... (opencode failed on it, 17/11)
        cwd = cwd[1].upper() + ":" + (cwd[2:] or "/")
    cwd = os.path.abspath(cwd)
    topic = a.topic or (lead["topic"] if lead else "geral")
    store.add_agent(conn, name, a.model, backends.backend_of(a.model), topic, task, cwd, a.tools, a.budget,
                    lead=lead["name"] if lead else None, may_spawn=bool(a.can_spawn))
    runner.spawn_detached(name)
    if not lead:
        office.ensure(conn)
    print(f"spawned {name} ({a.model}) on #{topic}" + (f", reporting to {lead['name']}" if lead else ""))


def cmd_grant(conn, a):
    if me() != store.BOSS:
        raise SystemExit("grant: only the boss gives that power")
    if not store.agent(conn, a.name):
        raise SystemExit(f"grant: no agent named {a.name}")
    store.update(conn, a.name, may_spawn=0 if a.off else 1)
    print(f"{a.name} {'may no longer' if a.off else 'may now'} start sub-agents (from its next run/ask)")


def cmd_status(conn, a):
    store.reap(conn)
    lead = caller()
    rows = store.children(conn, lead["name"]) if lead else store.agents(conn)
    if not rows:
        print("no agents")
        return
    now = time.time()
    total = 0.0
    for r in rows:
        total += r["cost"] or 0
        spent = (r["ended"] or now) - (r["started"] or now)
        print(f"{r['name']:10} {r['model']:22} #{r['topic']:14} {r['status']:8} {age(spent):>7} "
              f"${r['cost'] or 0:.3f} {r['out_tok'] or 0:>6}out  {backends.short(r['activity'] or '', 60)}")
    if lead:
        print(f"total ${total:.3f}")
        return
    print(f"total ${total:.3f}; unread for boss: {len(store.boss_unread(conn, mark=False))}")


def cmd_wait(conn, a):
    lead = caller()
    if lead:
        return lead_wait(conn, a, lead)
    deadline = time.time() + a.timeout
    while True:
        store.reap(conn)
        rows = [r for r in store.agents(conn) if not a.names or r["name"] in a.names]
        busy = [r["name"] for r in rows if r["status"] in ("working", "queued")]
        urgent = [m for m in store.boss_unread(conn, mark=False) if m["kind"] != "report"]
        from_user = [m for m in urgent if m["kind"] == "user"]
        if not busy or from_user or (urgent and not a.ignore_messages) or time.time() > deadline:
            break
        time.sleep(2)
    unread = store.boss_unread(conn)
    show(unread)
    print("still working: " + ", ".join(busy) if busy else "all finished")
    for m in unread:
        if m["kind"] == "user":
            print("MESSAGE FROM THE USER (office page): " + m["text"])


def lead_wait(conn, a, lead):
    for name in a.names:
        mine(name)
    deadline = time.time() + a.timeout
    while True:
        store.reap(conn)
        rows = [r for r in store.children(conn, lead["name"]) if not a.names or r["name"] in a.names]
        busy = [r["name"] for r in rows if r["status"] in ("working", "queued")]
        talk = [m for m in store.unread(conn, lead["name"], mark=False) if m["kind"] != "report"]
        if not busy or (talk and not a.ignore_messages) or time.time() > deadline:
            break
        time.sleep(2)
    show(store.unread(conn, lead["name"]))
    for r in rows:  # a report already taken by `read` is not shown again, but its state always is
        print(f"  {r['name']} ({r['model']}): {r['status']}, ${r['cost'] or 0:.3f}")
    print("still working: " + ", ".join(busy) if busy else "all finished")


def cmd_inbox(conn, a):
    rows = store.boss_unread(conn)
    show(rows) if rows else print("nothing new")


def cmd_feed(conn, a):
    show(store.feed(conn, a.n, a.topic))


def cmd_send(conn, a):
    text = " ".join(a.text)
    target = a.target
    if not target.startswith("#") and target != store.BOSS and not store.agent(conn, target):
        raise SystemExit(f"send: no agent named {target} (use #topic for a topic)")
    store.post(conn, me(), target, text)
    print("sent")


def cmd_ask(conn, a):
    agent = mine(a.name)
    if not agent:
        raise SystemExit(f"ask: no agent named {a.name}")
    if agent["status"] in ("working", "queued"):
        store.post(conn, me(), a.name, " ".join(a.text))
        print(f"{a.name} is working: sent as a message (it sees it at its next `read`)")
        return
    refusal = accounts.refuse_start(conn, a.name, agent["model"], agent["backend"])
    if refusal:
        raise SystemExit("ask: " + refusal)
    store.update(conn, a.name, status="queued", activity="na fila", ended=None, back=None, why=None)
    runner.spawn_detached(a.name, follow_up=" ".join(a.text))
    if me() == store.BOSS:
        office.ensure(conn)
    print(f"{a.name} resumed with the follow-up")


def cmd_stop(conn, a):
    lead = caller()
    pool = store.children(conn, lead["name"]) if lead else store.agents(conn)
    names = [r["name"] for r in pool] if a.all else a.names
    for name in names:
        mine(name)
        if runner.stop(conn, name):
            print(f"stopped {name}")


def cmd_log(conn, a):
    path = runner.paths(a.name)[3]
    if not os.path.exists(path):
        raise SystemExit("no output yet")
    lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    print("\n".join(backends.short(line, 400) for line in lines[-a.n:]))


def cmd_clear(conn, a):
    store.reap(conn)
    conn.execute("DELETE FROM agents WHERE status NOT IN ('working','queued')")
    if not store.agents(conn):
        conn.execute("DELETE FROM messages")
        conn.execute("DELETE FROM meta WHERE key<>'ui_seen'")
    print("cleared")


def cmd_ui(conn, a):
    started = not office.listening(a.port)
    url = office.ensure(conn, a.port, show=False)
    print(url)
    print("celular (mesma rede Wi-Fi):", office.phone_url(a.port))
    if not a.no_open and (started or not office.page_open(conn)):
        webbrowser.open(url)


# ---- worker side

def cmd_say(conn, a):
    agent = store.agent(conn, me())
    if not agent:
        raise SystemExit("say: only a worker has a topic (the boss uses: send #topic text)")
    store.post(conn, me(), "#" + agent["topic"], " ".join(a.text))
    print("ok")


def cmd_tell(conn, a):
    if a.name != store.BOSS and not store.agent(conn, a.name):
        raise SystemExit(f"tell: no agent named {a.name}")
    store.post(conn, me(), a.name, " ".join(a.text))
    print("ok")


def cmd_read(conn, a):
    if me() == store.BOSS:
        return cmd_inbox(conn, a)
    rows = store.unread(conn, me())
    show(rows) if rows else print("nothing new")


def cmd_hook(conn, a):
    """PostToolUse hook of Claude workers (17/11: agents never ran `read` mid-task and missed the boss): new
    messages go into the agent's context right after its next tool call. Silent when there is nothing new."""
    import json as _json
    try:
        sys.stdin.read()
    except Exception:
        pass
    if me() == store.BOSS:
        return
    rows = store.unread(conn, me())
    if not rows:
        return
    lines = [f"[{time.strftime('%H:%M:%S', time.localtime(m['ts']))}] {'REPORT ' if m['kind'] == 'report' else ''}"
             f"{m['sender']} -> {m['target']}: {m['text']}" for m in rows]
    text = "NEW TEAM MESSAGES (delivered automatically; messages from boss come first and override your plan):" + chr(10) + chr(10).join(lines)
    print(_json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))


def cmd_who(conn, a):
    agent = store.agent(conn, me())
    for r in store.agents(conn, agent["topic"] if agent else None):
        print(f"{r['name']} ({r['model']}, {r['status']}): {backends.short(r['task'], 100)}")


def cmd_run(conn, a):
    follow = open(a.follow_up_file, encoding="utf-8").read() if a.follow_up_file else None
    conn.close()
    runner.run(a.name, follow)


def cmd_serve(conn, a):
    conn.close()
    from team import server
    server.serve(a.port)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("spawn")
    p.add_argument("name", nargs="?")
    p.add_argument("task", nargs="*")
    p.add_argument("--model", default="haiku")
    p.add_argument("--topic")
    p.add_argument("--cwd")
    p.add_argument("--tools", choices=("full", "read"), default="full")
    p.add_argument("--budget", type=float)
    p.add_argument("--task-file")
    p.add_argument("--can-spawn", action="store_true")
    p = sub.add_parser("grant")
    p.add_argument("name")
    p.add_argument("--off", action="store_true")
    sub.add_parser("status")
    p = sub.add_parser("wait")
    p.add_argument("names", nargs="*")
    p.add_argument("--timeout", type=int, default=540)
    p.add_argument("--ignore-messages", action="store_true", help="return only when they finish, not on a message")
    sub.add_parser("inbox")
    p = sub.add_parser("feed")
    p.add_argument("--topic")
    p.add_argument("-n", type=int, default=30)
    p = sub.add_parser("send")
    p.add_argument("target")
    p.add_argument("text", nargs="+")
    p = sub.add_parser("ask")
    p.add_argument("name")
    p.add_argument("text", nargs="+")
    p = sub.add_parser("stop")
    p.add_argument("names", nargs="*")
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("log")
    p.add_argument("name")
    p.add_argument("-n", type=int, default=40)
    sub.add_parser("clear")
    p = sub.add_parser("ui")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-open", action="store_true")
    p = sub.add_parser("say")
    p.add_argument("text", nargs="+")
    p = sub.add_parser("tell")
    p.add_argument("name")
    p.add_argument("text", nargs="+")
    sub.add_parser("read")
    sub.add_parser("who")
    sub.add_parser("_hook")
    p = sub.add_parser("_run")
    p.add_argument("name")
    p.add_argument("--follow-up-file")
    p = sub.add_parser("_serve")
    p.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    conn = store.connect()
    globals()["conn_global"] = conn
    globals()["cmd_" + a.cmd.lstrip("_")](conn, a)


if __name__ == "__main__":
    main()
