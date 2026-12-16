"""Shared state of the team: agents and messages in one SQLite file (runs/team.db).

Every process (the boss CLI, each worker's runner, the UI server) opens the same file; nothing here
calls a model, so reading or showing the state costs no tokens.
"""
import os
import sqlite3
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get("TEAM_DB") or os.path.join(HERE, "runs", "team.db")
BOSS = "boss"
USER = "você"  # the person, writing to the boss from the office page

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
  name TEXT PRIMARY KEY, model TEXT, backend TEXT, topic TEXT, task TEXT, cwd TEXT, tools TEXT,
  status TEXT, activity TEXT, pid INTEGER, session TEXT, started REAL, ended REAL, beat REAL,
  cost REAL DEFAULT 0, in_tok INTEGER DEFAULT 0, out_tok INTEGER DEFAULT 0, turns INTEGER DEFAULT 0,
  runs INTEGER DEFAULT 0, budget REAL, report TEXT, cursor INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, sender TEXT, target TEXT, kind TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


_ready = set()  # database files this process already created/migrated: the schema work runs once per process


def connect():
    if DB in _ready and os.path.isfile(DB):
        conn = sqlite3.connect(DB, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=60000")
        return conn
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    conn = sqlite3.connect(DB, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=60000")
    conn.execute("PRAGMA journal_mode=WAL")  # persistent in the file: later connections are already in WAL mode
    conn.executescript(SCHEMA)
    have = {row[1] for row in conn.execute("PRAGMA table_info(agents)")}
    for column, kind in (("back", "REAL"), ("why", "TEXT"), ("lead", "TEXT"), ("may_spawn", "INTEGER DEFAULT 0")):
        if column not in have:
            try:
                conn.execute(f"ALTER TABLE agents ADD COLUMN {column} {kind}")
            except sqlite3.OperationalError:
                pass  # another process added it first
    _ready.add(DB)
    return conn


def agent(conn, name):
    row = conn.execute("SELECT * FROM agents WHERE name=?", (name,)).fetchone()
    return dict(row) if row else None


def agents(conn, topic=None):
    q = "SELECT * FROM agents" + (" WHERE topic=?" if topic else "") + " ORDER BY started"
    return [dict(r) for r in conn.execute(q, (topic,) if topic else ())]


def add_agent(conn, name, model, backend, topic, task, cwd, tools="full", budget=None, lead=None, may_spawn=False):
    """A new agent starts reading the topic from now on: older talk is not replayed to it.
    lead: the agent that spawned it (None = the boss); may_spawn: it may start sub-agents of its own."""
    last = conn.execute("SELECT COALESCE(MAX(id),0) FROM messages").fetchone()[0]
    conn.execute("DELETE FROM agents WHERE name=?", (name,))
    conn.execute(
        "INSERT INTO agents (name, model, backend, topic, task, cwd, tools, status, activity, started, beat, budget, cursor,"
        " lead, may_spawn) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (name, model, backend, topic, task, cwd, tools, "queued", "na fila", time.time(), time.time(), budget, last,
         lead, 1 if may_spawn else 0))


def lead_of(agent):
    return (agent or {}).get("lead") or BOSS


def children(conn, name):
    return [a for a in agents(conn) if a.get("lead") == name]


def update(conn, name, **fields):
    if not fields:
        return
    fields.setdefault("beat", time.time())
    keys = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE agents SET {keys} WHERE name=?", (*fields.values(), name))


def add_usage(conn, name, cost=0.0, in_tok=0, out_tok=0, turns=0):
    conn.execute("UPDATE agents SET cost=cost+?, in_tok=in_tok+?, out_tok=out_tok+?, turns=turns+?, beat=? WHERE name=?",
                 (cost or 0.0, in_tok or 0, out_tok or 0, turns or 0, time.time(), name))


def post(conn, sender, target, text, kind="chat"):
    """target: '#topic' (everyone on the topic), an agent name, or 'boss'."""
    cur = conn.execute("INSERT INTO messages (ts, sender, target, kind, text) VALUES (?,?,?,?,?)",
                       (time.time(), sender, target, kind, text))
    return cur.lastrowid


def unread(conn, name, mark=True):
    """Messages for one agent since its cursor: its topic's talk (not its own), direct messages and the
    reports of its own sub-agents."""
    me = agent(conn, name)
    if not me:
        return []
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM messages WHERE id>? AND sender<>? AND (target=? OR target=?) AND (kind<>'report' OR target=?)"
        " ORDER BY id", (me["cursor"], name, "#" + (me["topic"] or ""), name, name))]
    if mark:
        last = conn.execute("SELECT COALESCE(MAX(id),0) FROM messages").fetchone()[0]
        conn.execute("UPDATE agents SET cursor=? WHERE name=?", (last, name))
    return rows


def boss_unread(conn, mark=True):
    """What the boss has not seen yet: reports and messages addressed to it."""
    row = conn.execute("SELECT value FROM meta WHERE key='boss_cursor'").fetchone()
    cursor = int(row[0]) if row else 0
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM messages WHERE id>? AND sender<>? AND (target=? OR kind='report') ORDER BY id",
        (cursor, BOSS, BOSS))]
    if mark:
        last = conn.execute("SELECT COALESCE(MAX(id),0) FROM messages").fetchone()[0]
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('boss_cursor', ?)", (str(last),))
    return rows


def feed(conn, limit=200, topic=None, since=0):
    if topic:
        names = [a["name"] for a in agents(conn, topic)]
        marks = ",".join("?" * len(names)) or "''"
        rows = conn.execute(
            f"SELECT * FROM messages WHERE id>? AND (target=? OR sender IN ({marks}) OR target IN ({marks})) ORDER BY id DESC LIMIT ?",
            (since, "#" + topic, *names, *names, limit))
    else:
        rows = conn.execute("SELECT * FROM messages WHERE id>? ORDER BY id DESC LIMIT ?", (since, limit))
    return [dict(r) for r in rows][::-1]


def pid_alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def reap(conn):
    """A worker whose runner process is gone did not finish: mark it so nobody waits for it forever."""
    for a in agents(conn):
        if a["status"] in ("working", "queued") and a["pid"] and not pid_alive(a["pid"]):
            if time.time() - (a["beat"] or 0) > 5:
                update(conn, a["name"], status="error", activity="processo sumiu", ended=time.time())
