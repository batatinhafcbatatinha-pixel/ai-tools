"""One worker's life: build its brief, start its CLI, follow the output, store status, usage and report.

Runs as its own detached process (`team.py _run <name>`), so the boss's command returns at once.
"""
import os
import random
import subprocess
import sys
import threading
import time

from . import accounts, backends, store

TEAM_PY = os.path.join(store.HERE, "team.py")
RUNS = os.path.join(store.HERE, "runs", "team")
MAX_SUB = int(os.environ.get("TEAM_SUB_MAX") or 3)  # sub-agents one lead may have working at the same time

ROLE = """You are {name}, a worker agent in a team. Your lead is "{lead}"; you work on the topic "{topic}".
Do the task below yourself, with your tools, in the working directory {cwd}.

Team commands (run them in your shell exactly like this):
  python "{team}" say "text"          tell everyone on your topic (short: a finding, a question, what you took)
  python "{team}" tell NAME "text"    tell one agent, or your lead "{lead}"
  python "{team}" read                messages you have not seen yet (topic talk and direct ones)
  python "{team}" who                 who is on your topic and what each one is doing

Rules:
- {mates}
- Messages cost everyone tokens: write only what another agent needs (facts, paths, numbers), never greetings.
- Stay silent while you work: no plans, no narration. Use tools.
- Your FINAL message is your report to your lead ({lead}): what you did, the result with the evidence (paths, numbers,
  output), and what is still open. If you could not do it, say exactly what stopped you. Never claim an untested result.
- Provenance: in repositories that get published (recompilers, runtimes, ports), never paste, translate or adapt
  Sony SDK/BIOS/IRX code or decompiler/assembly output (of the SDK or of any game) into code, comments or commits;
  write from behaviour, public docs and tests. Never commit game files, generated code, dumps or third-party binaries.
  Never push. If a task seems to need any of that, stop and report it to the boss.
"""

LEAD = """
You may start helper agents (sub-agents) of your own to work for you. They report to you, not to the boss.
  python "{team}" spawn NAME --model M [--tools read] [--cwd DIR] --task-file FILE   (or "task" instead of --task-file)
  python "{team}" status                     your sub-agents: state, cost, what each is doing
  python "{team}" wait [NAME ...] [--timeout S]   blocks (no tokens) until they finish; prints their reports
  python "{team}" ask NAME "text"            follow-up to one of yours (or a message, if it is still working)
  python "{team}" stop NAME                  stop one of yours
Model order (user's rule): free helpers first, in this order:
  codex | opencode:opencode/big-pickle, opencode:opencode/minimax-m3.1-flash-free | ollama:gemma4:31b-cloud,
  ollama:nemotron-3-super:cloud | gemini | copilot
  A helper that ends "exhausted" is out of quota: move to the next one. You MAY use Claude instead whenever you judge
  it better for the part (hard reasoning, or the free ones failed/are out): haiku, sonnet or opus. Not fable.
At most {max_sub} of yours work at the same time. Use them for parts that are independent of what you do yourself
(reading/searching code, inventories, log reading, drafts, second opinions); keep tightly coupled edits for yourself.
Each sub-agent's task must be self-contained: paths, what to do, what NOT to do, and a clear "done" test. Tell them
"read only" (--tools read) unless they must edit; only one of you builds or runs the game at a time (it is your
job to keep that order). Verify their reports before you act on them; you stay responsible for the result and
your own final report must say what each sub-agent did.
"""

ALONE = "You are alone on this topic now; do not use say unless someone joins (check `who` only if the task needs it)."
SHARED = ("Others share your topic: {names}. Run `read` before you start and after each big step; "
          "say what part you take so nobody does the same work twice, and answer questions addressed to you.")


def paths(name):
    folder = os.path.join(RUNS, name)
    os.makedirs(folder, exist_ok=True)
    return folder, os.path.join(folder, "system.md"), os.path.join(folder, "brief.md"), os.path.join(folder, "output.log")


def role_text(conn, agent):
    mates = [a for a in store.agents(conn, agent["topic"])
             if a["name"] != agent["name"] and a["status"] in ("working", "queued")]
    names = ", ".join(f"{a['name']} ({backends.short(a['task'], 60)})" for a in mates)
    lead = store.lead_of(agent)
    text = ROLE.format(name=agent["name"], topic=agent["topic"], cwd=agent["cwd"], team=TEAM_PY, lead=lead,
                       mates=SHARED.format(names=names) if mates else ALONE)
    if agent.get("may_spawn"):
        text += LEAD.format(team=TEAM_PY, max_sub=MAX_SUB)
    return text


def run(name, follow_up=None):
    conn = store.connect()
    agent = store.agent(conn, name)
    if not agent:
        raise SystemExit(f"no agent named {name}")
    folder, system_file, brief_file, log_file = paths(name)
    role = role_text(conn, agent)
    task = follow_up or agent["task"]
    open(system_file, "w", encoding="utf-8").write(role)
    open(brief_file, "w", encoding="utf-8").write(role + "\n# Task\n" + task + "\n")
    store.update(conn, name, status="working", activity="começando", pid=os.getpid(), ended=None,
                 runs=(agent["runs"] or 0) + 1)
    lead = store.lead_of(agent)
    store.post(conn, lead, name, backends.short(task, 300), kind="task")
    env = dict(os.environ, TEAM_AGENT=name, TEAM_DB=store.DB, MSYS_NO_PATHCONV="1", PYTHONIOENCODING="utf-8")
    try:
        if agent["backend"] == "mock":
            report, failed = mock(conn, agent, task)
        else:
            report, failed = cli(conn, agent, system_file, brief_file, log_file, task, env, bool(follow_up))
    except Exception as error:  # the report must say why a worker died
        report, failed = f"runner error: {error!r}", True
    current = store.agent(conn, name) or {}
    if current.get("status") == "stopped":
        return
    report = (report or "").strip() or "(no final message)"
    tired = backends.exhaustion(report[-3000:]) if failed else None
    if tired:
        store.update(conn, name, status="exhausted", ended=time.time(), report=report, activity="esgotado",
                     pid=None, why=tired[0], back=tired[1])
        store.post(conn, name, lead, f"ESGOTADO: {tired[0]}" + (
            time.strftime(" (volta %d/%m %H:%M)", time.localtime(tired[1])) if tired[1] else " (sem previsão de volta)")
            + "\n" + report[-1500:], kind="report")
        return
    store.update(conn, name, status="error" if failed else "done", ended=time.time(), report=report,
                 activity="falhou" if failed else "terminou", pid=None, why=None, back=None)
    store.post(conn, name, lead, report, kind="report")


def cli(conn, agent, system_file, brief_file, log_file, task, env, resume):
    name = agent["name"]
    argv, stdin_text = backends.command(agent, system_file, brief_file, resume)
    is_claude = agent["backend"] == "claude"
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    # PWD inherited from Git Bash (/c/...) made opencode try to chdir there and fail (17/11): match the real cwd
    env = dict(env, PWD=agent["cwd"])
    side = accounts.split(agent["model"])[1] if is_claude else None  # opus@secundaria: not the live account
    if side:
        env.update(accounts.side_env(side))
    proc = subprocess.Popen(argv, cwd=agent["cwd"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, creationflags=flags)
    store.update(conn, name, pid=proc.pid)

    def feed():
        try:
            proc.stdin.write((task if is_claude else (stdin_text or "")).encode("utf-8"))
            proc.stdin.close()
        except OSError:
            pass
    threading.Thread(target=feed, daemon=True).start()

    result, failed, tail, refused = None, False, [], 0

    def kill():
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        else:
            proc.kill()
    limit = threading.Timer(float(os.environ.get("TEAM_TIMEOUT_MIN") or 1440) * 60, kill)  # a day: a shorter limit killed agents (and their runs, leaving the lock) mid-wait
    limit.daemon = True
    limit.start()
    with open(log_file, "ab") as log:
        log.write(f"\n=== run {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n".encode())
        for raw in proc.stdout:
            log.write(raw)
            log.flush()
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            if is_claude:
                ev = backends.claude_event(line)
                if ev.get("session"):
                    store.update(conn, name, session=ev["session"])
                if ev.get("activity"):
                    store.update(conn, name, activity=ev["activity"])
                if "usage" in ev:
                    # a resumed session reports the cost of the whole session again: count only what is new
                    key = f"cost:{name}:{ev.get('session') or ''}"
                    seen = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
                    total = ev["usage"]["cost"]
                    ev["usage"]["cost"] = max(0.0, total - float(seen[0])) if seen else total
                    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, str(max(total, float(seen[0]) if seen else 0.0))))
                    store.add_usage(conn, name, **ev["usage"])
                    result, failed = ev["result"], ev["error"] or ev.get("subtype", "").startswith("error")
                    if failed and ev.get("subtype"):
                        result = f"{ev['subtype']}: {result}"
                elif not line.startswith("{"):
                    tail.append(line)
            else:
                tail.append(line)
                del tail[:-80]
                store.update(conn, name, activity=backends.short(line))
                if backends.RETRYING.search(line):
                    refused += 1
                    if refused == 3:  # the service keeps refusing: a CLI that retries forever would never report
                        tail.append("team: stopped after 3 refusals from the model service (limit or overload)")
                        kill()
    code = proc.wait()
    limit.cancel()
    accounts.side_sync(side)
    if result is None:
        result = "\n".join(tail[-60:])[-4000:]
        failed = code != 0
    return result, failed


def mock(conn, agent, task):
    """A worker without a model: types, chats on its topic and reports. For demos and tests."""
    name, topic = agent["name"], agent["topic"]
    rng = random.Random(name)
    mood = agent["model"].split(":", 1)[1] if ":" in agent["model"] else ""
    steps = ["lendo o código", "Grep: TODO", "Bash: python tools/check.py", "Edit: src/main.c", "pensando…",
             "Read: docs/notes.md", "Bash: ninja -C build", "comparando resultados"]
    lines = ["peguei a parte dos headers", "alguém já olhou o arquivo de config?", "achei: o offset é 0x40",
             "confirmo, bate com o que medi", "vou testar a hipótese do cache", "pronto do meu lado"]
    for step in range(rng.randint(5, 9)):
        if (store.agent(conn, name) or {}).get("status") == "stopped":
            return "", False
        store.update(conn, name, activity=rng.choice(steps))
        time.sleep(rng.uniform(1.5, 3.5))
        for message in store.unread(conn, name):
            if message["sender"] == store.BOSS:
                store.post(conn, name, store.BOSS, f"recebido: {backends.short(message['text'], 40)}")
        if rng.random() < 0.45:
            store.post(conn, name, "#" + topic, rng.choice(lines))
        store.add_usage(conn, name, cost=0.0, in_tok=rng.randint(200, 900), out_tok=rng.randint(20, 200), turns=1)
    if mood == "tired":
        return "You've hit your usage limit. Your limit resets in 2h 15m.", True
    if mood == "gone":
        return "Error: monthly quota exceeded for this model.", True
    if mood == "fail":
        return "Traceback: something broke in the tool", True
    return f"(mock) tarefa simulada concluída: {backends.short(task, 80)}", False


def spawn_detached(name, follow_up=None):
    """Start the runner as an independent process and return its pid."""
    argv = [sys.executable, TEAM_PY, "_run", name]
    if follow_up:
        folder = paths(name)[0]
        extra = os.path.join(folder, "followup.md")
        open(extra, "w", encoding="utf-8").write(follow_up)
        argv += ["--follow-up-file", extra]
    log = open(os.path.join(paths(name)[0], "runner.log"), "ab")
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP | 0x01000000  # breakaway from job
    env = dict(os.environ, TEAM_DB=store.DB)
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=flags,
                                env=env, cwd=store.HERE)
    except OSError:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env, cwd=store.HERE,
                                creationflags=flags & ~0x01000000)
    return proc.pid


def stop(conn, name):
    agent = store.agent(conn, name)
    if not agent or agent["status"] not in ("working", "queued"):
        return False
    store.update(conn, name, status="stopped", activity="parado pelo chefe", ended=time.time())
    if agent["pid"]:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(agent["pid"])], capture_output=True)
        else:
            try:
                os.kill(agent["pid"], 15)
            except OSError:
                pass
    return True
