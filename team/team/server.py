"""The office view: a local HTTP server that shows the database. No model is ever called from here."""
import json
import os
import secrets
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import backends, runner, store

UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml"}


def access_key():
    """Key a device other than this PC must send (?k=...): the page can message and stop agents."""
    path = os.path.join(store.HERE, "runs", "office-key.txt")
    if not os.path.isfile(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").write(secrets.token_urlsafe(9))
    return open(path).read().strip()


GONE_AFTER = float(os.environ.get("TEAM_GONE_MIN") or 30) * 60  # a finished agent leaves the office after this


def gone_home(row, now):
    """Finished long ago: not drawn any more (the row stays in the database for status, log and ask)."""
    if row["status"] in ("working", "queued"):
        return False
    ended = row.get("ended") or row.get("beat") or row.get("started") or now
    if row["status"] == "exhausted" and row.get("back"):
        return now > row["back"] + GONE_AFTER
    return now - ended > (GONE_AFTER * 8 if row["status"] == "exhausted" else GONE_AFTER)


def helpers():
    """The free helper models and when each comes back: runs/helpers.json, kept by the boss.

    Each entry: name, family (colour and mark), state ok | weak | out, back (ISO local time or null), note.
    """
    try:
        with open(os.path.join(os.path.dirname(store.DB), "helpers.json"), encoding="utf-8") as handle:
            rows = json.load(handle)
    except (OSError, ValueError):
        return []
    for row in rows:
        try:
            row["back"] = time.mktime(time.strptime(row["back"], "%Y-%m-%dT%H:%M:%S")) if row.get("back") else None
        except (TypeError, ValueError):
            row["back"] = None
    return rows


SEEN_EVERY = 10  # seconds between 'ui_seen' writes; office.SEEN_AFTER only needs it within 15 minutes
_seen = [0.0]  # when this process last wrote it (0 = never, so a restarted server writes on its first request)


def state():
    conn = store.connect()
    try:
        store.reap(conn)
        if time.time() - _seen[0] >= SEEN_EVERY:  # the page polls every 1.5 s: don't commit (fsync) on each poll
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('ui_seen', ?)", (str(time.time()),))
            _seen[0] = time.time()
        now = time.time()
        rows = [row for row in store.agents(conn) if not gone_home(row, now)]
        for row in rows:
            row["family"] = backends.family(row["model"])
            row["task"] = (row["task"] or "")[:2000]
            row["report"] = (row["report"] or "")[:6000]
        return {"now": time.time(), "agents": rows, "messages": store.feed(conn, 150), "helpers": helpers()}
    finally:
        conn.close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body, kind="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        if self.client_address[0] in ("127.0.0.1", "::1"):
            return True
        sent = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("k", [""])[0]
        return secrets.compare_digest(sent, access_key())

    def do_GET(self):
        if not self.allowed():
            return self.reply(403, {"error": "open the address with its ?k= key"})
        path = self.path.split("?", 1)[0]
        if path == "/api/state":
            return self.reply(200, state())
        name = "index.html" if path == "/" else os.path.basename(path)
        full = os.path.join(UI, name)
        if not os.path.isfile(full):
            return self.reply(404, {"error": "not found"})
        self.reply(200, open(full, "rb").read(), TYPES.get(os.path.splitext(name)[1], "application/octet-stream"))

    def do_POST(self):
        if not self.allowed():
            return self.reply(403, {"error": "key missing"})
        if self.headers.get("Origin", "").rstrip("/") not in ("", f"http://{self.headers.get('Host')}"):
            return self.reply(403, {"error": "cross-origin"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self.reply(400, {"error": "bad json"})
        route = self.path.split("?", 1)[0]
        conn = store.connect()
        try:
            if route == "/api/send":
                target, text = str(body.get("target") or ""), str(body.get("text") or "").strip()
                if target == store.BOSS and text:
                    store.post(conn, store.USER, store.BOSS, text, kind="user")
                    return self.reply(200, {"ok": True})
                if not text or not (target.startswith("#") or store.agent(conn, target)):
                    return self.reply(400, {"error": "target or text missing"})
                store.post(conn, store.BOSS, target, text)
                return self.reply(200, {"ok": True})
            if route == "/api/stop":
                return self.reply(200, {"ok": runner.stop(conn, str(body.get("name") or ""))})
            self.reply(404, {"error": "not found"})
        finally:
            conn.close()


def serve(port):
    access_key()
    ThreadingHTTPServer(("" if os.environ.get("TEAM_UI_LAN", "1") != "0" else "127.0.0.1", port), Handler).serve_forever()
