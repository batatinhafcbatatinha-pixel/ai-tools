"""boss_watch.py: one line on stdout for everything the boss must react to. No model is called.

  - a message or report addressed to the boss
  - an agent that stops working (done, error, exhausted, stopped)
  - the Claude account changing; on the small account every Claude worker but one opus is stopped (team/accounts.py)
  - a run lock that looks abandoned (the directory exists while no game, emulator or compiler runs)

Meant for a background monitor of the boss session: python boss_watch.py [LOCK_DIR ...]
"""
import os
import sqlite3
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from team import accounts, store as team_store  # noqa: E402
DB = os.environ.get("TEAM_DB") or os.path.join(HERE, "runs", "team.db")
LOCKS = sys.argv[1:]
BUSY = ("app.exe", "kyty_emulator.exe", "ngfx.exe", "ngfx-capture.exe", "ngfx-replay.exe", "ninja.exe", "cc1plus.exe", "clang-cl.exe", "lld-link.exe", "relinker.exe",
        "cmake.exe", "clang.exe", "clang++.exe", "cl.exe", "link.exe", "ld.lld.exe", "git.exe", "committed.exe")
STALE_AFTER = 300  # seconds a lock may exist with none of BUSY running (a configure step or a submodule fetch is quiet)


def rows(query, *args, conn=None):
    if conn is not None:
        return conn.execute(query, args).fetchall()
    conn = sqlite3.connect(DB, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(query, args).fetchall()
    finally:
        conn.close()


def busy():
    listing = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace").stdout.lower()
    return any(f'"{image}"' in listing for image in BUSY)


try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass


def say(text):
    print(" ".join(text.split())[:900], flush=True)


last = rows("SELECT COALESCE(MAX(id), 0) AS top FROM messages")[0]["top"]
states = {row["name"]: row["status"] for row in rows("SELECT name, status FROM agents")}
idle_since = {}
while True:
    conn = None
    try:
        conn = team_store.connect()  # one connection per round (was five: each open/close costs more than the queries)
        for row in rows("SELECT id, sender, kind, text FROM messages WHERE id > ? AND target = 'boss' ORDER BY id", last, conn=conn):
            say(f"{'REPORT' if row['kind'] == 'report' else 'MESSAGE'} from {row['sender']}: {row['text']}")
        # an agent talking on a topic, or to a colleague who is no longer running, is waiting for an answer nobody gives
        for row in rows("SELECT id, sender, target, text FROM messages WHERE id > ? AND sender != 'boss' AND target != 'boss' AND kind != 'task' ORDER BY id", last, conn=conn):
            if row["target"].startswith("#"):
                say(f"TOPIC {row['target']} from {row['sender']}: {row['text']}")
            elif states.get(row["target"]) not in ("working", "queued"):
                say(f"UNHEARD {row['sender']} wrote to {row['target']} who is {states.get(row['target'])}: {row['text']}")
        last = max(last, rows("SELECT COALESCE(MAX(id), 0) AS top FROM messages", conn=conn)[0]["top"])
        for row in rows("SELECT name, model, status FROM agents", conn=conn):
            before = states.get(row["name"])
            if before != row["status"]:
                states[row["name"]] = row["status"]
                if row["status"] not in ("working", "queued"):
                    say(f"AGENT {row['name']} ({row['model']}) is now {row['status']} (was {before})")
        account = accounts.current()
        if account != getattr(accounts, "seen", account):
            say(f"ACCOUNT Claude account is now {account}")
        accounts.seen = account
        stopped = accounts.enforce(conn)
        if stopped:
            say(f"ACCOUNT {accounts.SMALL} active: stopped " + ", ".join(f"{n} ({m})" for n, m in stopped)
                + " (only one opus may run on it)")
        idle = None  # tasklist takes ~0.5 s: run it at most once per round, however many locks there are
        for lock in LOCKS:
            if os.path.isdir(lock) and (idle if idle is not None else (idle := not busy())):
                idle_since.setdefault(lock, time.time())
                if time.time() - idle_since[lock] > STALE_AFTER:
                    try:  # the run that took it was killed (its agent's turn ended): nobody will ever release it
                        os.rmdir(lock)
                        say(f"LOCK {lock} was abandoned (nothing ran for {STALE_AFTER} s): removed, waiting runs go on")
                    except OSError as error:
                        say(f"LOCK {lock} looks abandoned but could not be removed: {error!r}")
                    idle_since.pop(lock, None)
            else:
                idle_since.pop(lock, None)
    except (sqlite3.Error, OSError) as error:
        print(f"watch error: {error!r}", file=sys.stderr, flush=True)
    finally:
        if conn is not None:
            conn.close()
    time.sleep(5)
