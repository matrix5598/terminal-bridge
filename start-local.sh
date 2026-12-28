#!/usr/bin/env bash
# Terminal Bridge: local start on Linux and on Windows inside WSL2 (Genzlabs, MIT)
# Run: ./start-local.sh [project-folder] [session-name]
# Starts relay + agent in tmux on 127.0.0.1 only. Secrets live in ~/.terminal-bridge (chmod 600).
# In WSL2 it also registers the connector in Claude Desktop for Windows (through wsl.exe).
set -euo pipefail
TB="$(cd "$(dirname "$0")" && pwd)"
PROJ="${1:-}"
SESSION="${2:-claude-main}"
D="$HOME/.terminal-bridge"
VENV="$D/venv"
MCPR="${TB_MCP_REMOTE_VERSION:-0.18.4}"   # pinned mcp-remote version (supply chain)
umask 077
mkdir -p "$D"; chmod 700 "$D"
echo "== Terminal Bridge: local start (Linux / WSL2) =="

need() { command -v "$1" >/dev/null 2>&1; }
if ! need tmux; then
  echo "tmux is missing. Install it first, for example: sudo apt install tmux python3-venv"; exit 1
fi
need python3 || { echo "python3 is missing: sudo apt install python3 python3-venv"; exit 1; }
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" -q install -r "$TB/requirements.txt"

rnd() { "$VENV/bin/python" -c 'import secrets;print(secrets.token_urlsafe(32))'; }
sha() { printf %s "$1" | "$VENV/bin/python" -c 'import hashlib,sys;print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())'; }
secret() { local f="$D/$1"; [ -s "$f" ] || { rnd > "$f"; chmod 600 "$f"; }; cat "$f"; }

AGENT="$(secret token)"
CONN="$(secret connector)"
[ -s "$D/ntfy-topic" ] || { echo "gz-tb-$(rnd | tr -dc 'a-zA-Z0-9' | head -c 28)" > "$D/ntfy-topic"; chmod 600 "$D/ntfy-topic"; }
TOPIC="$(cat "$D/ntfy-topic")"
if [ ! -f "$D/pin-hash" ] && [ -t 0 ]; then
  echo "Optional: choose an approval PIN (4 to 12 digits). Even if someone or the AI gets an approval link, only you can approve."
  "$VENV/bin/python" -c 'import sys; sys.path.insert(0, sys.argv[1]); import tbridge; p = tbridge.ask_pin(); print(tbridge.make_pin_hash(p) if p else "")' "$TB" > "$D/pin-hash"
fi
PINHASH="$(cat "$D/pin-hash" 2>/dev/null || true)"

if [ ! -f "$D/config.json" ] || [ -n "${TB_ROOTS:-}" ]; then
  printf '%s\n' "{\"relay\": \"ws://127.0.0.1:8787/agent\", \"allowed_roots\": [\"${TB_ROOTS:-~/dev}\"], \"max_text\": 8000, \"backend\": \"tmux\", \"policy\": {\"mode\": \"guard\"}}" > "$D/config.json"
fi
chmod 600 "$D/config.json"

# relay reads its settings from a private env file (hashes only), not from the command line
printf 'BRIDGE_AGENT_TOKEN_SHA256=%s\nBRIDGE_CONNECTOR_SECRET_SHA256=%s\nBRIDGE_APPROVAL_PIN_HASH='%s'\nBRIDGE_PUSH_URL=https://ntfy.sh/%s\nHOST=127.0.0.1\nPORT=8787\n' \
  "$(sha "$AGENT")" "$(sha "$CONN")" "$PINHASH" "$TOPIC" > "$D/relay.env"
chmod 600 "$D/relay.env"

tmux has-session -t '=tb-relay' 2>/dev/null || tmux new-session -d -s tb-relay -c "$TB" \
  "set -a; . '$D/relay.env'; set +a; exec '$VENV/bin/python' relay.py"
sleep 2
tmux has-session -t '=tb-agent' 2>/dev/null || tmux new-session -d -s tb-agent -c "$TB" "exec '$VENV/bin/python' agent.py"

cat > "$D/mcp-local.sh" <<EOF
#!/usr/bin/env bash
# Started by Claude Desktop. Reads the connector secret at runtime.
S="\$(cat "$D/connector")"
exec npx -y mcp-remote@$MCPR "http://127.0.0.1:8787/mcp/\$S" --allow-http
EOF
chmod 700 "$D/mcp-local.sh"

# WSL2: register in Claude Desktop for Windows
if grep -qi microsoft /proc/version 2>/dev/null && need cmd.exe && need wslpath; then
  APPDATA_WIN="$(cmd.exe /c 'echo %APPDATA%' 2>/dev/null | tr -d '\r')"
  if [ -n "$APPDATA_WIN" ]; then
    CFG="$(wslpath "$APPDATA_WIN")/Claude/claude_desktop_config.json"
    mkdir -p "$(dirname "$CFG")"
    [ -f "$CFG" ] && cp "$CFG" "$CFG.bak-$(date +%Y%m%d%H%M%S)" || echo '{}' > "$CFG"
    "$VENV/bin/python" - "$CFG" "$D/mcp-local.sh" "${WSL_DISTRO_NAME:-}" <<'PY'
import json, sys
p, script, distro = sys.argv[1], sys.argv[2], sys.argv[3]
c = json.load(open(p, encoding="utf-8-sig"))
args = (["-d", distro] if distro else []) + ["--", "bash", "-lc", script]
c.setdefault("mcpServers", {}).setdefault("terminal-bridge", {"command": "wsl.exe", "args": args})
json.dump(c, open(p, "w", encoding="utf-8"), indent=2)
PY
    echo "Claude Desktop (Windows) now has a terminal-bridge entry. Needs Node.js inside WSL for npx (e.g. sudo apt install nodejs npm)."
  fi
fi

if [ -n "$PROJ" ]; then
  PROJ="${PROJ/#\~/$HOME}"
  tmux has-session -t "=$SESSION" 2>/dev/null || tmux new-session -d -s "$SESSION" -c "$PROJ"
fi

echo
echo "OK. Running in tmux: tb-relay, tb-agent ${PROJ:+$SESSION}"
echo "Watch: tmux attach -t <session>   (detach: Ctrl-b then d)"
echo "Phone push: subscribe to this ntfy topic (keep it private): $TOPIC"
echo "Restart Claude Desktop once. Then ask: \"List my terminal sessions.\""
