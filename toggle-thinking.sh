#!/usr/bin/env bash
# SmolLM3 thinking switch.  Usage: ./toggle-thinking.sh on | off | status
# Takes effect live (settings cache TTL ~2s) — no app restart needed.
cd "$(dirname "$0")"
case "${1:-status}" in
  on)  V=true ;;
  off) V=false ;;
  *)   V="" ;;
esac
./venv/bin/python - "$V" <<'PY'
import json, sys
v = sys.argv[1]
p = "data/settings.json"
d = json.load(open(p))
if v in ("true", "false"):
    d["thinking_enabled"] = (v == "true")
    json.dump(d, open(p, "w"), indent=2, ensure_ascii=False)
state = "ON (/think — raciocina)" if d.get("thinking_enabled", True) else "OFF (/no_think — rápido)"
print("thinking:", state)
PY
