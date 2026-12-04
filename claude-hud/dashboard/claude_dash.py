"""Claude Dash - painel em tempo real das sessoes do Claude Code.

Le os transcripts em ~/.claude/projects e os dados da status line em
~/.claude/dashboard/status. Nao conversa com o modelo: custo zero de tokens.
Teclas: 1-9 filtra uma sessao, 0 mostra todas, q sai.
"""
import glob
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlparse

from rich import box
from rich.console import Console, Group
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

try:
    import msvcrt
except ImportError:
    msvcrt = None

HOME = os.path.expanduser("~")
PROJECTS = os.path.join(HOME, ".claude", "projects")
BASE = os.path.dirname(os.path.abspath(__file__))
STATUS_DIR = os.path.join(BASE, "status")
PID_FILE = os.path.join(BASE, "dash.pid")

WINDOW_SECONDS = 3 * 3600   # mostra sessoes com atividade nas ultimas 3h
ACTIVE_SECONDS = 90         # "trabalhando" se mexeu no ultimo 1m30
SCAN_EVERY = 1.0
FAR = datetime.min.replace(tzinfo=timezone.utc)

FILE_TOOLS = {"Edit", "Write", "NotebookEdit", "MultiEdit"}
SESSION_COLORS = ["bright_cyan", "bright_magenta", "bright_yellow", "bright_green", "bright_blue",
                  "orange1", "orchid", "spring_green2", "light_coral"]

# nome -> (icone, rotulo, cor)
TOOLS = {
    "Edit": ("📝", "Editou", "yellow"),
    "MultiEdit": ("📝", "Editou", "yellow"),
    "Write": ("📄", "Criou", "yellow"),
    "NotebookEdit": ("📝", "Notebook", "yellow"),
    "Read": ("📖", "Leu", "green"),
    "Grep": ("🔎", "Procurou", "green"),
    "Glob": ("📂", "Listou", "green"),
    "Bash": ("💻", "Comando", "red"),
    "PowerShell": ("💻", "Comando", "red"),
    "WebFetch": ("🌐", "Abriu link", "magenta"),
    "WebSearch": ("🔍", "Pesquisou", "magenta"),
    "Agent": ("🤖", "Subagente", "cyan"),
    "Task": ("🤖", "Subagente", "cyan"),
    "Skill": ("🧩", "Skill", "cyan"),
    "TodoWrite": ("📋", "Tarefas", "blue"),
}


def tool_style(name):
    if name in TOOLS:
        return TOOLS[name]
    if name.startswith("mcp__"):
        return ("🔌", short(name.split("__")[-1], 11), "blue")
    return ("🔧", short(name, 11), "white")


def short(s, n):
    s = str(s).replace("\r", " ").replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def fmt_tokens(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1000:
        return f"{n / 1000:.0f}k"
    return str(n)


def ago(ts):
    if ts is None:
        return ""
    s = int((datetime.now().astimezone() - ts).total_seconds())
    if s < 5:
        return "agora"
    if s < 60:
        return f"há {s}s"
    if s < 3600:
        return f"há {s // 60} min"
    return f"há {s // 3600}h{(s % 3600) // 60:02d}"


def parse_ts(ts):
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
    except Exception:
        return None


def tool_target(inp):
    if not isinstance(inp, dict):
        return ""
    for key in ("file_path", "notebook_path", "url", "query", "command", "pattern", "description", "prompt", "skill", "path"):
        if inp.get(key):
            return str(inp[key])
    return ""


def path_text(p, width):
    """nome do arquivo em destaque + pasta em cinza."""
    p = p.replace(HOME, "~")
    d, name = os.path.split(p.replace("/", os.sep))
    t = Text(name, style="bold")
    room = width - len(name) - 2
    if d and room > 6:
        d = d if len(d) <= room else "…" + d[-(room - 1):]
        t.append("  " + d, style="grey50")
    return t


def link_text(k, width):
    if k.startswith("?"):
        return Text("🔍 ", style="magenta") + Text(short(k[1:], width - 3), style="italic")
    u = urlparse(k)
    rest = (u.path + ("?" + u.query if u.query else "")).rstrip("/")
    t = Text("🌐 ", style="magenta") + Text(u.netloc or k, style="bold")
    room = width - len(u.netloc) - 3
    if rest and room > 4:
        t.append(short(rest, room), style="grey50")
    return t


class Session:
    def __init__(self, sid, color):
        self.sid = sid
        self.color = color
        self.title = ""
        self.cwd = ""
        self.model = ""
        self.usage = {}          # message id -> usage (linhas repetidas do mesmo id)
        self.last_usage = None
        self.last_ts = None
        self.tools = 0
        self.now = ("idle", None)  # (tipo, detalhe) do ultimo evento

    @property
    def name(self):
        return os.path.basename(self.cwd.rstrip("/" + chr(92))) if self.cwd else self.sid[:8]

    def totals(self):
        out = read = 0
        for u in self.usage.values():
            out += u.get("output_tokens", 0) or 0
            read += sum(u.get(k, 0) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        return out, read

    def context_tokens(self):
        u = self.last_usage or {}
        return sum(u.get(k, 0) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))


class Tracker:
    def __init__(self):
        self.offsets = {}
        self.sessions = {}
        self.feed = []           # [ts, sid, is_sub, tool, target, falhou]
        self.by_id = {}          # tool_use id -> item do feed

    def session_for(self, path):
        rel = os.path.relpath(path, PROJECTS).split(os.sep)
        is_sub = "subagents" in rel
        sid = rel[1] if is_sub else os.path.splitext(rel[1])[0]
        if sid not in self.sessions:
            self.sessions[sid] = Session(sid, SESSION_COLORS[len(self.sessions) % len(SESSION_COLORS)])
        return self.sessions[sid], is_sub

    def scan(self):
        now = time.time()
        paths = glob.glob(os.path.join(PROJECTS, "*", "*.jsonl"))
        paths += glob.glob(os.path.join(PROJECTS, "*", "*", "subagents", "*.jsonl"))
        changed = False
        for p in sorted(paths, key=lambda x: os.path.getmtime(x) if os.path.exists(x) else 0):
            try:
                st = os.stat(p)
            except OSError:
                continue
            if p not in self.offsets and now - st.st_mtime > WINDOW_SECONDS:
                continue
            off, left = self.offsets.get(p, (0, b""))
            if st.st_size < off:
                off, left = 0, b""
            if st.st_size == off:
                continue
            with open(p, "rb") as f:
                f.seek(off)
                chunk = f.read()
            off += len(chunk)
            lines = (left + chunk).split(b"\n")
            left = lines.pop()
            self.offsets[p] = (off, left)
            sess, is_sub = self.session_for(p)
            for line in lines:
                if line.strip():
                    try:
                        self.ingest(sess, is_sub, json.loads(line))
                    except Exception:
                        pass
            changed = True
        if changed:
            self.feed.sort(key=lambda r: r[0] or FAR)
            del self.feed[:-1500]
            if len(self.by_id) > 3000:
                keep = {id(x) for x in self.feed}
                self.by_id = {k: v for k, v in self.by_id.items() if id(v) in keep}

    def ingest(self, sess, is_sub, d):
        typ = d.get("type")
        if typ == "ai-title" and d.get("aiTitle"):
            sess.title = d["aiTitle"]
            return
        if d.get("cwd") and not is_sub:
            sess.cwd = d["cwd"]
        ts = parse_ts(d["timestamp"]) if d.get("timestamp") else None
        if ts and (sess.last_ts is None or ts > sess.last_ts):
            sess.last_ts = ts
        msg = d.get("message") or {}
        if typ == "user":
            for c in msg.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("is_error"):
                    item = self.by_id.get(c.get("tool_use_id"))
                    if item:
                        item[5] = True
        if typ == "user" and not is_sub:
            content = msg.get("content")
            if isinstance(content, str) or (isinstance(content, list) and any(
                    isinstance(c, dict) and c.get("type") == "text" for c in content)):
                sess.now = ("thinking", None)
            return
        if typ != "assistant":
            return
        if msg.get("model") and not msg["model"].startswith("<"):
            sess.model = msg["model"]
        if msg.get("id") and msg.get("usage"):
            sess.usage[msg["id"]] = msg["usage"]
            if not is_sub:
                sess.last_usage = msg["usage"]
        for c in msg.get("content") or []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "text" and c.get("text", "").strip() and not is_sub:
                sess.now = ("text", None)
            if c.get("type") != "tool_use":
                continue
            name = c.get("name", "?")
            inp = c.get("input") or {}
            target = tool_target(inp)
            sess.tools += 1
            sess.now = ("tool", (name, target))
            if name == "WebSearch":
                target = "?" + target
            item = [ts, sess.sid, is_sub, name, target, False]
            self.feed.append(item)
            if c.get("id"):
                self.by_id[c["id"]] = item

    def visible_sessions(self):
        now = datetime.now().astimezone()
        ss = [s for s in self.sessions.values() if s.last_ts and (now - s.last_ts).total_seconds() <= WINDOW_SECONDS]
        return sorted(ss, key=lambda s: s.last_ts, reverse=True)


def load_status():
    out = {}
    for p in glob.glob(os.path.join(STATUS_DIR, "*.json")):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            out[d.get("session_id")] = d
        except Exception:
            pass
    return out


# ---------------------------------------------------------------- render

def meter(pct, width, colors=("green", "yellow", "red")):
    pct = max(0.0, min(100.0, float(pct)))
    filled = int(round(width * pct / 100))
    color = colors[0] if pct < 60 else colors[1] if pct < 85 else colors[2]
    return Text("━" * filled, style=color) + Text("━" * (width - filled), style="grey23")


def fmt_reset(v):
    try:
        if isinstance(v, (int, float)):
            dt = datetime.fromtimestamp(v if v < 1e12 else v / 1000).astimezone()
        else:
            dt = parse_ts(str(v))
        mins = max(int((dt - datetime.now().astimezone()).total_seconds() // 60), 0)
        h, m = divmod(mins, 60)
        d, h = divmod(h, 24)
        rel = f"{d}d {h}h" if d else (f"{h}h{m:02d}" if h else f"{m} min")
        when = f"{dt:%H:%M}" if d == 0 else f"{['seg','ter','qua','qui','sex','sáb','dom'][dt.weekday()]} {dt:%H:%M}"
        return rel, when
    except Exception:
        return "?", "?"


def limits_panel(statuses, width):
    newest = sorted(statuses.values(), key=lambda d: d.get("_captured_at", 0), reverse=True)
    rl = next((s["rate_limits"] for s in newest if s.get("rate_limits")), None)
    rows = []
    if not rl:
        rows.append(Text.assemble(("  Sem dados de limite ainda. ", "grey62"),
                                  ("Eles chegam pela status line depois da próxima resposta do Claude.", "grey50")))
    else:
        labels = {"five_hour": "Janela de 5h", "seven_day": "Semana", "seven_day_opus": "Semana (Opus)",
                  "seven_day_sonnet": "Semana (Sonnet)"}
        bar_w = max(10, min(40, width - 70))
        for key, val in rl.items():
            if not isinstance(val, dict):
                continue
            pct = val.get("used_percentage", val.get("utilization"))
            if pct is None:
                continue
            pct = float(pct)
            rel, when = fmt_reset(val.get("resets_at"))
            col = "green" if pct < 60 else "yellow" if pct < 85 else "red"
            rows.append(Text.assemble(
                (f"  {labels.get(key, key.replace('_', ' ')):<15}", "bold"), meter(pct, bar_w),
                (f"  {pct:3.0f}% usado", f"bold {col}"), ("  ·  ", "grey37"),
                (f"{100 - pct:.0f}% livre", "bold"), ("  ·  libera em ", "grey62"), (rel, "bold cyan"),
                (f" (às {when})", "grey62")))
    if newest:
        cost = sum(((s.get("cost") or {}).get("total_cost_usd") or 0) for s in newest)
        if cost:
            rows.append(Text(f"  Custo equivalente em API: ${cost:.2f}", style="grey50"))
    return Panel(Group(*rows), title="[bold] ⏳ Uso do plano ", title_align="left",
                 border_style="magenta", box=box.ROUNDED, padding=(0, 1))


def now_doing(s, active):
    if not active:
        return Text("aguardando você", style="grey50")
    kind, det = s.now
    if kind == "thinking":
        return Text("🤔 pensando…", style="italic")
    if kind == "text":
        return Text("💬 respondendo", style="italic")
    if kind == "tool":
        name, target = det
        icon, label, color = tool_style(name)
        t = Text(f"{icon} {label} ", style=color)
        tgt = os.path.basename(target.replace("/", os.sep)) if name in FILE_TOOLS or name == "Read" else target
        return t + Text(short(tgt, 40), style="white")
    return Text("—", style="grey50")


def sessions_panel(tr, statuses, sel):
    now = datetime.now().astimezone()
    t = Table(box=box.SIMPLE_HEAD, expand=True, pad_edge=False, header_style="grey62", show_edge=False)
    t.add_column("#", width=2, justify="right")
    t.add_column("Sessão", ratio=3, no_wrap=True, overflow="ellipsis")
    t.add_column("Status", width=18, no_wrap=True)
    t.add_column("Fazendo agora", ratio=3, no_wrap=True, overflow="ellipsis")
    t.add_column("Contexto", width=17, no_wrap=True)
    t.add_column("Gerou", justify="right", width=6)
    t.add_column("Leu", justify="right", width=7)
    t.add_column("Ações", justify="right", width=5)
    for i, s in enumerate(tr.visible_sessions(), 1):
        age = (now - s.last_ts).total_seconds()
        active = age < ACTIVE_SECONDS
        status = Text("● trabalhando", style="bold green") if active else Text(f"○ parada {ago(s.last_ts)}", style="grey50")
        name = Text("■ ", style=s.color) + Text(s.name, style=f"bold {s.color}")
        if s.title:
            name.append("  " + s.title, style="white" if active else "grey62")
        st = statuses.get(s.sid) or {}
        cw = st.get("context_window") or {}
        pct = cw.get("used_percentage")
        ctx_tok = s.context_tokens()
        if pct is not None:
            ctx = meter(pct, 8, ("green", "yellow", "red")) + Text(f" {pct:3.0f}%")
        elif ctx_tok:
            ctx = Text(f"{fmt_tokens(ctx_tok)} tokens", style="grey70")
        else:
            ctx = Text("—", style="grey50")
        out, read = s.totals()
        dim = sel is not None and sel != s.sid
        t.add_row(Text(str(i), style="bold reverse" if sel == s.sid else "grey62"), name, status, now_doing(s, active),
                  ctx, fmt_tokens(out), fmt_tokens(read), str(s.tools), style="grey37" if dim else None)
    return Panel(t, title="[bold] 🖥  Sessões abertas ", title_align="left", border_style="blue",
                 box=box.ROUNDED, padding=(0, 1))


def feed_panel(tr, rows, sel, width):
    items = [r for r in tr.feed if sel is None or r[1] == sel][-rows:][::-1]
    t = Table(box=None, expand=True, show_header=False, pad_edge=False, padding=(0, 1))
    t.add_column(width=9, style="grey62", no_wrap=True)
    t.add_column(width=14, no_wrap=True, overflow="ellipsis")
    t.add_column(width=15, no_wrap=True)
    t.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    tgt_w = max(20, width - 46)
    for ts, sid, sub, name, target, failed in items:
        s = tr.sessions[sid]
        who = Text("■ ", style=s.color) + Text(s.name, style=s.color)
        if sub:
            who = Text("🤖 ", style="cyan") + Text(s.name, style=s.color)
        icon, label, color = tool_style(name)
        if name in FILE_TOOLS or name == "Read":
            tgt = path_text(target, tgt_w)
        elif name in ("WebFetch", "WebSearch"):
            tgt = link_text(target, tgt_w)
        else:
            tgt = Text(short(target, tgt_w), style="grey85")
        if failed:
            label_t = Text(f"✗  {label}", style="bold red")
            tgt.stylize("strike grey50")
            tgt.append("  falhou/bloqueado", style="red")
        else:
            label_t = Text(f"{icon} {label}", style=color)
        t.add_row(ago(ts), who, label_t, tgt)
    if not items:
        t.add_row("", "", Text("nada ainda", style="grey50"), "")
    return Panel(t, title="[bold] ⚡ O que está acontecendo ", title_align="left",
                 subtitle="[grey50]🤖 = subagente   [red]✗[/] = falhou ou foi bloqueado", subtitle_align="right",
                 border_style="green", box=box.ROUNDED, padding=(0, 1))


def ranking(tr, sel, kinds, rows):
    count, last = Counter(), {}
    for ts, sid, _, name, target, failed in tr.feed:
        if name in kinds and target and not failed and (sel is None or sid == sel):
            count[target] += 1
            last[target] = ts
    return sorted(count, key=lambda k: last[k] or FAR, reverse=True)[:rows], count


def files_panel(tr, sel, rows, width):
    keys, count = ranking(tr, sel, FILE_TOOLS, rows)
    t = Table(box=None, expand=True, show_header=False, pad_edge=False)
    t.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    t.add_column(width=4, justify="right", style="grey62")
    for k in keys:
        t.add_row(Text("📝 ", style="yellow") + path_text(k, width - 12), f"{count[k]}×")
    if not keys:
        t.add_row(Text("nenhum arquivo alterado", style="grey50"), "")
    return Panel(t, title="[bold] 📁 Arquivos alterados ", title_align="left", border_style="yellow",
                 box=box.ROUNDED, padding=(0, 1))


def links_panel(tr, sel, rows, width):
    keys, count = ranking(tr, sel, {"WebFetch", "WebSearch"}, rows)
    t = Table(box=None, expand=True, show_header=False, pad_edge=False)
    t.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    t.add_column(width=4, justify="right", style="grey62")
    for k in keys:
        t.add_row(link_text(k, width - 12), f"{count[k]}×")
    if not keys:
        t.add_row(Text("nenhum site acessado", style="grey50"), "")
    return Panel(t, title="[bold] 🌐 Sites e pesquisas ", title_align="left", border_style="magenta",
                 box=box.ROUNDED, padding=(0, 1))


def header(tr, sel):
    vis = tr.visible_sessions()
    now = datetime.now().astimezone()
    working = sum(1 for s in vis if (now - s.last_ts).total_seconds() < ACTIVE_SECONDS)
    t = Text.assemble((" ◆ CLAUDE DASH ", "bold black on bright_magenta"), "  ",
                      (f"{working} trabalhando", "bold green"), ("  ·  ", "grey37"),
                      (f"{len(vis) - working} paradas", "grey62"))
    if sel:
        s = tr.sessions[sel]
        t.append("  ·  filtrando: ", style="grey62")
        t.append(f"■ {s.name}", style=f"bold {s.color}")
    t.append(f"   {datetime.now():%H:%M:%S}", style="grey62")
    return t


def footer():
    keys = [("1-9", "ver só uma sessão"), ("0", "ver todas"), ("q", "sair")]
    t = Text(" ")
    for k, label in keys:
        t.append(f" {k} ", style="bold black on grey70")
        t.append(f" {label}   ", style="grey62")
    t.append("Este painel não gasta tokens: ele só lê os arquivos que o Claude grava.", style="grey42")
    return t


def render(tr, console, sel):
    statuses = load_status()
    w, h = console.size
    n = len(tr.visible_sessions())
    has_limits = any(s.get("rate_limits") for s in statuses.values())
    limits_h = 6 if has_limits else 3
    sess_h = 4 + max(n, 1)
    bottom_h = max(5, min(10, (h - limits_h - sess_h - 2) // 3))
    feed_rows = max(3, h - limits_h - sess_h - bottom_h - 4)
    layout = Layout()
    layout.split_column(
        Layout(header(tr, sel), size=1),
        Layout(limits_panel(statuses, w), size=limits_h),
        Layout(sessions_panel(tr, statuses, sel), size=sess_h),
        Layout(feed_panel(tr, feed_rows, sel, w), name="feed"),
        Layout(name="bottom", size=bottom_h),
        Layout(footer(), size=1),
    )
    half = w // 2
    layout["bottom"].split_row(
        Layout(files_panel(tr, sel, bottom_h - 2, half)),
        Layout(links_panel(tr, sel, bottom_h - 2, half)),
    )
    return layout


def read_key():
    if msvcrt and msvcrt.kbhit():
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            msvcrt.getwch()
            return None
        return ch
    return None


def main():
    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))
    if os.name == "nt":
        os.system("title Claude Dash")
        os.system("chcp 65001 >nul")
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    console = Console()
    tr = Tracker()
    tr.scan()
    sel = None
    try:
        with Live(render(tr, console, sel), console=console, screen=True, auto_refresh=False) as live:
            last_scan = 0.0
            while True:
                key = read_key()
                redraw = False
                if key in ("q", "Q"):
                    break
                if key == "0":
                    sel, redraw = None, True
                elif key and key.isdigit():
                    vis = tr.visible_sessions()
                    idx = int(key) - 1
                    if idx < len(vis):
                        sel, redraw = vis[idx].sid, True
                if time.time() - last_scan >= SCAN_EVERY:
                    tr.scan()
                    last_scan = time.time()
                    redraw = True
                if redraw:
                    live.update(render(tr, console, sel), refresh=True)
                time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            os.remove(PID_FILE)
        except OSError:
            pass


if __name__ == "__main__":
    main()
