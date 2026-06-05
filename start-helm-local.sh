#!/usr/bin/env bash
# Clean LOCAL startup for Helm on this 8GB Mac.
#
# Chat model: SmolLM3 served by llama.cpp (stays resident -> no cold-load 500s).
# Thinking SWITCH: the `thinking_enabled` setting injects /think or /no_think
#   into the system prompt (the SmolLM3 jinja template honors it).
#   Toggle: ./toggle-thinking.sh on | off   (or edit data/settings.json)
# Embeddings: Ollama all-minilm. Close Cursor/Chrome to keep RAM free.

set -uo pipefail
cd "$(dirname "$0")"

PORT="${APP_PORT:-7860}"
GGUF="data/llama_models/SmolLM3-Q4_K_M.gguf"
APP_PY=""

for candidate in \
  "$PWD/venv/bin/python" \
  "$PWD/venv/bin/python3" \
  "$PWD/../odysseus/venv/bin/python" \
  "$PWD/../odysseus/venv/bin/python3"; do
  if [ -x "$candidate" ]; then
    APP_PY="$candidate"
    break
  fi
done

if [ -z "$APP_PY" ]; then
  echo "Helm could not find a project Python environment."
  echo "Run ./start-macos.sh once in this repo to create ./venv,"
  echo "or keep the original ../odysseus/venv available for reuse."
  exit 1
fi

if [ "$APP_PY" != "$PWD/venv/bin/python" ] && [ "$APP_PY" != "$PWD/venv/bin/python3" ]; then
  echo "Reusing Python environment from ${APP_PY%/bin/*}"
fi

if [ -n "${DEBUG+x}" ]; then
  DEBUG_NORMALIZED="$(printf '%s' "$DEBUG" | tr '[:upper:]' '[:lower:]')"
  case "$DEBUG_NORMALIZED" in
    1|0|true|false|yes|no|on|off)
      ;;
    *)
      echo "Ignoring non-boolean DEBUG=${DEBUG} for Helm startup"
      unset DEBUG
      ;;
  esac
  unset DEBUG_NORMALIZED
fi

# 1) Ollama (embeddings: all-minilm). Start if down.
if ! curl -s --max-time 3 http://localhost:11434/api/tags >/dev/null 2>&1; then
  echo "Starting Ollama..."
  open -a Ollama
  until curl -s --max-time 3 http://localhost:11434/api/tags >/dev/null 2>&1; do sleep 1; done
fi

# 2) llama.cpp server for SmolLM3 (official GGUF -> real /think reasoning).
if ! curl -s --max-time 2 http://127.0.0.1:8081/health 2>/dev/null | grep -q '"ok"'; then
  echo "Starting SmolLM3 (llama.cpp) on :8081..."
  /opt/homebrew/bin/llama-server -m "$GGUF" --alias smollm3 --jinja \
    --reasoning-budget -1 -c 8192 --host 127.0.0.1 --port 8081 \
    >/tmp/llamasrv.log 2>&1 &
  for i in $(seq 1 120); do
    curl -s --max-time 2 http://127.0.0.1:8081/health 2>/dev/null | grep -q '"ok"' && break
    sleep 1
  done
  echo "SmolLM3 ready on :8081"
fi

# 3) Helm app (reads .env: EMBEDDING_URL/MODEL set; default model = smollm3).
echo "Starting Helm on http://localhost:${PORT}"
exec "$APP_PY" -m uvicorn app:app --host 127.0.0.1 --port "${PORT}"
