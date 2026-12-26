#!/bin/bash
# End-to-end test: relay + agent + MCP calls against a throwaway tmux server.
set -e
cd "$(dirname "$0")/.."
T=$(mktemp -d); mkdir -p "$T/dev/app" "$T/home/.terminal-bridge"
AT=$(python3 -c "import secrets;print(secrets.token_urlsafe(32))"); CS=$(python3 -c "import secrets;print(secrets.token_urlsafe(24))")
echo "{\"allowed_roots\":[\"$T/dev\"],\"relay\":\"ws://127.0.0.1:8799/agent\"}" > "$T/home/.terminal-bridge/config.json"
export TMUX_TMPDIR="$T"
BRIDGE_AGENT_TOKEN_SHA256=$(printf %s "$AT" | sha256sum | cut -d' ' -f1) BRIDGE_CONNECTOR_SECRET_SHA256=$(printf %s "$CS" | sha256sum | cut -d' ' -f1) \
  BRIDGE_PUBLIC_URL=http://127.0.0.1:8799 PORT=8799 python3 relay.py > "$T/relay.log" 2>&1 & RP=$!
sleep 1
HOME="$T/home" BRIDGE_AGENT_TOKEN="$AT" python3 agent.py > "$T/agent.log" 2>&1 & AP=$!
sleep 1.5
trap 'kill $RP $AP 2>/dev/null; tmux kill-server 2>/dev/null; rm -rf "$T"' EXIT
rpc(){ curl -s -X POST "http://127.0.0.1:8799/mcp/$CS" -H 'content-type: application/json' -d "$1"; }
call(){ rpc "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\",\"params\":{\"name\":\"$1\",\"arguments\":$2}}"; }
pass=0; fail=0
check(){ if echo "$2" | grep -q "$3"; then echo "PASS $1"; pass=$((pass+1)); else echo "FAIL $1: $2"; fail=$((fail+1)); fi; }
check "tools/list" "$(rpc '{"jsonrpc":"2.0","id":1,"method":"tools/list"}')" "send_text"
check "new session" "$(call new_session "{\"name\":\"app\",\"cwd\":\"$T/dev/app\"}")" '\\"ok\\": true'
check "folder outside allowlist" "$(call new_session '{"name":"x","cwd":"/etc"}')" "not allowed"
check "bad session name" "$(call new_session "{\"name\":\"a;b\",\"cwd\":\"$T/dev/app\"}")" "letters, digits"
call send_text '{"session":"app","text":"echo bridge-ok-42"}' >/dev/null; sleep 0.5
check "read output" "$(call read_output '{"session":"app","lines":5}')" "bridge-ok-42"
check "risky needs approval" "$(call send_text '{"session":"app","text":"DROP TABLE t"}')" "approve"
check "key allowlist" "$(call press_key '{"session":"app","key":"C-z"}')" "not allowed"
check "wrong connector secret" "$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:8799/mcp/wrong -d '{}')" "404"
touch "$T/home/.terminal-bridge/PAUSE"
check "kill switch" "$(call list_sessions '{}')" "Paused"
echo "$pass passed, $fail failed"; [ $fail -eq 0 ]
