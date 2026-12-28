#!/bin/zsh
# Terminal Bridge: local one-click start on macOS (Genzlabs, MIT)
# Double-click in Finder, or run: ./start-local.command [project-folder] [session-name] ["first prompt"]
# Starts relay + agent in tmux on 127.0.0.1 only, registers the connector in Claude Desktop
# and (optionally) starts Claude Code in a recorded tmux session. Secrets live only in the Keychain.
set -e
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.homebrew/bin:$HOME/.local/bin:$PATH"
TB="$(cd "$(dirname "$0")" && pwd)"
PROJ="${1:-}"
SESSION="${2:-claude-main}"
START="${3:-}"
VENV="$HOME/.terminal-bridge/venv"
mkdir -p "$HOME/.terminal-bridge"; chmod 700 "$HOME/.terminal-bridge"
echo "== Terminal Bridge: local start =="

# 1) Werkzeuge
command -v tmux >/dev/null || brew install tmux
command -v asciinema >/dev/null || brew install asciinema || true
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" -q install -r "$TB/requirements.txt"

kc_get() { security find-generic-password -s "$1" -w 2>/dev/null || true; }
kc_set() { security delete-generic-password -s "$1" >/dev/null 2>&1 || true
           security add-generic-password -s "$1" -a "$USER" -w "$2"; }
rnd() { "$VENV/bin/python" -c 'import secrets;print(secrets.token_urlsafe(32))'; }
sha() { printf %s "$1" | shasum -a 256 | cut -d' ' -f1; }

# 2) Secrets (created once, afterwards read from the Keychain)
AGENT="$(kc_get terminal-bridge)";            [ -n "$AGENT" ] || { AGENT="$(rnd)"; kc_set terminal-bridge "$AGENT"; }
CONN="$(kc_get terminal-bridge-connector)";   [ -n "$CONN" ]  || { CONN="$(rnd)";  kc_set terminal-bridge-connector "$CONN"; }
TOPIC="$(kc_get terminal-bridge-ntfy)";       NEWTOPIC=0
[ -n "$TOPIC" ] || { TOPIC="gz-tb-$(rnd | tr -dc 'a-zA-Z0-9' | head -c 28)"; kc_set terminal-bridge-ntfy "$TOPIC"; NEWTOPIC=1; }
# Optional approval PIN (asked once). Only the PBKDF2 hash is stored. Skip with Enter.
PINHASH="$(kc_get terminal-bridge-pin-hash)"
if [ -z "$PINHASH" ] && [ -t 0 ] && [ -z "$(kc_get terminal-bridge-pin-skip)" ]; then
  echo "Optional: choose an approval PIN (4 to 12 digits). Even if someone or the AI gets an approval link, only you can approve."
  PINHASH="$("$VENV/bin/python" -c 'import sys; sys.path.insert(0, sys.argv[1]); import tbridge; p = tbridge.ask_pin(); print(tbridge.make_pin_hash(p) if p else "")' "$TB")"
  if [ -n "$PINHASH" ]; then kc_set terminal-bridge-pin-hash "$PINHASH"; else kc_set terminal-bridge-pin-skip 1; fi
fi

# keep an existing config (your allowed_roots, policy and apps); TB_ROOTS=... rewrites it
if [ ! -f "$HOME/.terminal-bridge/config.json" ] || [ -n "${TB_ROOTS:-}" ]; then
  ( umask 077; printf '%s\n' "{\"relay\": \"ws://127.0.0.1:8787/agent\", \"allowed_roots\": [\"${TB_ROOTS:-~/dev}\"], \"max_text\": 8000, \"backend\": \"tmux\", \"policy\": {\"mode\": \"guard\"}}" > "$HOME/.terminal-bridge/config.json" )
fi
chmod 600 "$HOME/.terminal-bridge/config.json"

# 3) Relay und Agent in tmux (nur 127.0.0.1, kein offener Port nach außen)
tmux has-session -t '=tb-relay' 2>/dev/null || tmux new-session -d -s tb-relay -c "$TB" \
  "env BRIDGE_AGENT_TOKEN_SHA256=$(sha "$AGENT") BRIDGE_CONNECTOR_SECRET_SHA256=$(sha "$CONN") BRIDGE_APPROVAL_PIN_HASH='$PINHASH' BRIDGE_PUSH_URL=https://ntfy.sh/$TOPIC HOST=127.0.0.1 PORT=8787 '$VENV/bin/python' relay.py"
sleep 2
tmux has-session -t '=tb-agent' 2>/dev/null || tmux new-session -d -s tb-agent -c "$TB" "'$VENV/bin/python' agent.py"

# 4) Wrapper für Claude Desktop: liest das Secret erst zur Laufzeit aus dem Schlüsselbund
MCPR="${TB_MCP_REMOTE_VERSION:-0.18.4}"   # pinned mcp-remote version (supply chain), override with TB_MCP_REMOTE_VERSION
cat > "$HOME/.terminal-bridge/mcp-local.sh" <<EOF
#!/bin/zsh
export PATH="/opt/homebrew/bin:/usr/local/bin:\$PATH"
S="\$(security find-generic-password -s terminal-bridge-connector -w)"
exec npx -y mcp-remote@$MCPR "http://127.0.0.1:8787/mcp/\$S" --allow-http
EOF
chmod 700 "$HOME/.terminal-bridge/mcp-local.sh"
CFG="$HOME/Library/Application Support/Claude/claude_desktop_config.json"
if [ -f "$CFG" ]; then cp "$CFG" "$CFG.bak-$(date +%Y%m%d%H%M%S)"; else echo '{}' > "$CFG"; fi
"$VENV/bin/python" - "$CFG" "$HOME/.terminal-bridge/mcp-local.sh" <<'EOF'
import json,sys
p,w=sys.argv[1],sys.argv[2]
c=json.load(open(p)); c.setdefault("mcpServers",{})
c["mcpServers"].setdefault("terminal-bridge",{"command":w,"args":[]})
json.dump(c,open(p,"w"),indent=2)
EOF

# 5) Optional: Claude Code session in the project, recorded with asciinema
if [ -n "$PROJ" ]; then
  PROJ="${PROJ/#\~/$HOME}"
  mkdir -p "$PROJ/docs/demo"
  if ! tmux has-session -t "=$SESSION" 2>/dev/null; then
    CMD="claude --model opus"; [ -n "$START" ] && CMD="$CMD '$START'"
    if command -v asciinema >/dev/null; then
      tmux new-session -d -s "$SESSION" -c "$PROJ" "asciinema rec -q '$PROJ/docs/demo/session-$(date +%Y%m%d-%H%M).cast' -c \"$CMD\""
    else
      tmux new-session -d -s "$SESSION" -c "$PROJ" "$CMD"
    fi
  fi
  osascript -e "tell application \"Terminal\" to do script \"tmux attach -t $SESSION\"" -e 'tell application "Terminal" to activate' >/dev/null 2>&1 || true
fi

echo
echo "OK. Running in tmux: tb-relay, tb-agent ${PROJ:+$SESSION}"
echo "Watch: tmux attach -t <session>   (detach: Ctrl-b then d)"
if true; then
  echo
  echo "Phone push: subscribe to this topic in the ntfy app (keep it private):"
  echo "   $TOPIC"
fi
echo
echo "Quit and reopen Claude Desktop once (Cmd+Q). It now has the terminal-bridge tools."
echo "Show the topic again later: security find-generic-password -s terminal-bridge-ntfy -w"
