"""Chamado pelo hook SessionStart: abre o dashboard numa nova aba se ele
ainda nao estiver rodando. Nao imprime nada (stdout do SessionStart vai pro contexto)."""
import ctypes
import os
import shutil
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
PID_FILE = os.path.join(BASE, "dash.pid")
DASH = os.path.join(BASE, "claude_dash.py")


def running():
    try:
        pid = int(open(PID_FILE).read().strip())
    except Exception:
        return False
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    k32.GetExitCodeProcess(h, ctypes.byref(code))
    k32.CloseHandle(h)
    return code.value == 259  # STILL_ACTIVE


def main():
    sys.stdin.read() if not sys.stdin.isatty() else None
    if running():
        return
    py = sys.executable.replace("pythonw.exe", "python.exe")
    # DETACHED_PROCESS stops wt.exe (an app alias) from opening the tab.
    flags = 0x00000200  # CREATE_NEW_PROCESS_GROUP
    wt = shutil.which("wt")
    if wt:
        cmd = [wt, "-w", "0", "new-tab", "--title", "Claude Dash", py, DASH]
    else:
        cmd = ["cmd", "/c", "start", "Claude Dash", py, DASH]
    subprocess.Popen(cmd, creationflags=flags, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
