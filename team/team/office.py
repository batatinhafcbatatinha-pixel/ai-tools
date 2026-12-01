"""Opens the office by itself: any command that puts an agent to work calls ensure().

The server is started when it is not running, and the page is opened in the browser when no page has asked
for the state lately (the page keeps asking even in a background tab). TEAM_NO_UI=1 turns this off.
"""
import os
import socket
import subprocess
import sys
import time
import webbrowser

from . import store

PORT = int(os.environ.get("TEAM_UI_PORT") or 8765)
SEEN_AFTER = 900  # seconds without a page asking for the state = no page is open (a background tab is
# throttled by the browser to about one request a minute, so a short window reopened the page every time)


def listening(port=PORT):
    with socket.socket() as probe:
        probe.settimeout(0.3)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def start(port=PORT):
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
    os.makedirs(os.path.join(store.HERE, "runs"), exist_ok=True)
    log = open(os.path.join(store.HERE, "runs", "ui-server.log"), "ab")
    subprocess.Popen([sys.executable, os.path.join(store.HERE, "team.py"), "_serve", "--port", str(port)],
                     stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=flags, cwd=store.HERE,
                     env=dict(os.environ, TEAM_DB=store.DB))
    for _ in range(30):
        if listening(port):
            return True
        time.sleep(0.2)
    return False


def phone_url(port=PORT):
    """Address for another device on the same network; it carries the access key."""
    from . import server
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # no packet is sent: only picks the outgoing interface
            host = probe.getsockname()[0]
        except OSError:
            host = "127.0.0.1"
    return f"http://{host}:{port}/?k={server.access_key()}"


def page_open(conn, within=SEEN_AFTER):
    row = conn.execute("SELECT value FROM meta WHERE key='ui_seen'").fetchone()
    return bool(row) and time.time() - float(row[0]) < within


def tab_returns(conn, since, wait=75):
    """After a server restart an open tab asks again by itself; True as soon as one does."""
    end = time.time() + wait
    while time.time() < end:
        row = conn.execute("SELECT value FROM meta WHERE key='ui_seen'").fetchone()
        if row and float(row[0]) >= since:
            return True
        time.sleep(1)
    return False


def ensure(conn=None, port=PORT, show=True):
    """Returns the URL. Never raises: the office must not stop the work."""
    url = f"http://127.0.0.1:{port}/"
    if os.environ.get("TEAM_NO_UI"):
        return url
    try:
        own = conn is None
        conn = conn or store.connect()
        started, had_page = False, page_open(conn)
        if not listening(port):
            began = time.time()
            started = start(port)
            if started and had_page and tab_returns(conn, began, 8):
                started = False
        if show and (started or not page_open(conn)):
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('ui_seen', ?)", (str(time.time()),))
            webbrowser.open(url)
        if own:
            conn.close()
    except Exception:
        pass
    return url
