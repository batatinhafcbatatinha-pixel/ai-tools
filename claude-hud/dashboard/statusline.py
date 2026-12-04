"""Status line do Claude Code: salva o JSON recebido (limites, custo, contexto)
para o dashboard ler, e imprime uma linha curta. Roda local, nao gasta tokens."""
import json
import os
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
STATUS_DIR = os.path.join(BASE, "status")


def main():
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    try:
        data = json.loads(raw)
    except Exception:
        print("Claude")
        return
    data["_captured_at"] = time.time()
    os.makedirs(STATUS_DIR, exist_ok=True)
    sid = data.get("session_id") or "unknown"
    tmp = os.path.join(STATUS_DIR, sid + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, os.path.join(STATUS_DIR, sid + ".json"))

    parts = [(data.get("model") or {}).get("display_name") or "Claude"]
    ctx = data.get("context_window") or {}
    if ctx.get("used_percentage") is not None:
        parts.append(f"ctx {ctx['used_percentage']:.0f}%")
    rl = data.get("rate_limits") or {}
    five = rl.get("five_hour") or {}
    if five.get("used_percentage") is not None:
        parts.append(f"5h {five['used_percentage']:.0f}%")
    print(" | ".join(parts))


if __name__ == "__main__":
    main()
