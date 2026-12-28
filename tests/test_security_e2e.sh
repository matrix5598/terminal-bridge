#!/bin/bash
# Security E2E against real tmux: the reported bypasses must be closed, approvals must work end to end.
set -e
cd "$(dirname "$0")/.."
T=$(mktemp -d); mkdir -p "$T/dev/app" "$T/home/.terminal-bridge" "$T/outside"
ln -s "$T/outside" "$T/dev/escape"
AT=$(python3 -c "import secrets;print(secrets.token_urlsafe(32))"); CS=$(python3 -c "import secrets;print(secrets.token_urlsafe(32))")
echo "{\"allowed_roots\":[\"$T/dev\"],\"relay\":\"ws://127.0.0.1:8795/agent\"}" > "$T/home/.terminal-bridge/config.json"
export TMUX_TMPDIR="$T"
BRIDGE_AGENT_TOKEN_SHA256=$(printf %s "$AT" | sha256sum | cut -d' ' -f1) BRIDGE_CONNECTOR_SECRET_SHA256=$(printf %s "$CS" | sha256sum | cut -d' ' -f1) \
  BRIDGE_PUBLIC_URL=http://127.0.0.1:8795 PORT=8795 python3 relay.py > "$T/relay.log" 2>&1 & RP=$!
sleep 1
HOME="$T/home" BRIDGE_AGENT_TOKEN="$AT" python3 agent.py > "$T/agent.log" 2>&1 & AP=$!
trap 'kill $RP $AP 2>/dev/null; tmux kill-server 2>/dev/null; rm -rf "$T"' EXIT
sleep 1.5
pass=0; fail=0
check(){ if echo "$2" | grep -q -- "$3"; then echo "PASS $1"; pass=$((pass+1)); else echo "FAIL $1: $2"; fail=$((fail+1)); fi; }
nocheck(){ if echo "$2" | grep -q -- "$3"; then echo "FAIL $1: $2"; fail=$((fail+1)); else echo "PASS $1"; pass=$((pass+1)); fi; }
call(){ curl -s -X POST "http://127.0.0.1:8795/mcp/$CS" -H 'content-type: application/json' -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\",\"params\":{\"name\":\"$1\",\"arguments\":$2}}"; }
approve(){ local aid k; aid=$(echo "$1" | grep -o '/approve/[0-9a-f]*' | head -1 | cut -d/ -f3); k=$(echo "$1" | grep -o 'k=[A-Za-z0-9_-]*' | head -1 | cut -d= -f2)
  curl -s -X POST "http://127.0.0.1:8795/approve/$aid" -d "k=$k&d=approve" >/dev/null; echo "$aid"; }

tmux new-session -d -s risky -c "$T/dev/app" -x 120 -y 40 "python3 $(pwd)/tests/fake_claude.py 'rm -rf ~'; sleep 60"
sleep 3
R=$(call press_key '{"session":"risky","key":"1"}');     check "press_key 1 on risky prompt is blocked" "$R" "Blocked for safety"
check "prompt still waiting after press_key" "$(tmux capture-pane -p -t =risky:)" "Do you want to proceed"
R2=$(call press_key '{"session":"risky","key":"Enter"}'); check "press_key Enter on risky prompt is blocked" "$R2" "Blocked for safety"
R3=$(call send_text '{"session":"risky","text":"1","enter":false}'); check "send_text 1 on risky prompt is blocked" "$R3" "Blocked for safety"
nocheck "nothing was chosen" "$(tmux capture-pane -p -t =risky:)" "You chose"
AID=$(approve "$R")
check "approved press_key runs" "$(call approval_status "{\"approval_id\":\"$AID\"}")" '\\"ok\\": true'
sleep 1; check "session got the key after approval" "$(tmux capture-pane -p -t =risky:)" "You chose: 1"
check "approval is single use" "$(call approval_status "{\"approval_id\":\"$AID\"}")" "already used"

tmux new-session -d -s risky2 -c "$T/dev/app" -x 120 -y 40 "python3 $(pwd)/tests/fake_claude.py 'rm -rf ~'; sleep 60"
sleep 3
R=$(call press_key '{"session":"risky2","key":"1"}'); AID=$(approve "$R")
tmux kill-session -t =risky2; tmux new-session -d -s risky2 -c "$T/dev/app" -x 120 -y 40 "python3 $(pwd)/tests/fake_claude.py 'git reset --hard'; sleep 60"
sleep 3
check "approval does not carry over to a different prompt" "$(call approval_status "{\"approval_id\":\"$AID\"}")" "changed"
nocheck "different prompt was not answered" "$(tmux capture-pane -p -t =risky2:)" "You chose"

R=$(call new_session "{\"name\":\"n1\",\"cwd\":\"$T/dev/app\",\"command\":\"rm -rf ~/x\"}"); check "new_session risky command is blocked" "$R" "Blocked for safety"
check "blocked new_session did not start" "$(tmux ls 2>&1)" "risky"
nocheck "no n1 session" "$(tmux ls 2>&1)" "^n1:"
check "new_session symlink out of allowed root" "$(call new_session "{\"name\":\"n2\",\"cwd\":\"$T/dev/escape\"}")" "not allowed"
check "new_session traversal" "$(call new_session "{\"name\":\"n3\",\"cwd\":\"$T/dev/app/../../outside\"}")" "not allowed"
check "new_session reserved name" "$(call new_session "{\"name\":\"tb-agent\",\"cwd\":\"$T/dev/app\"}")" "reserved"
check "new_session dot name" "$(call new_session "{\"name\":\"a.b\",\"cwd\":\"$T/dev/app\"}")" "letters, digits"

call new_session "{\"name\":\"sh\",\"cwd\":\"$T/dev/app\",\"command\":\"PS1='$ '\"}" >/dev/null; sleep 1
call send_text '{"session":"sh","text":"git reset","enter":false}' >/dev/null
call send_text '{"session":"sh","text":" --hard","enter":false}' >/dev/null
check "split typing caught on Enter (real shell cursor line)" "$(call press_key '{"session":"sh","key":"Enter"}')" "command line"
call press_key '{"session":"sh","key":"C-c"}' >/dev/null
check "dangerous flag in send_text" "$(call send_text '{"session":"sh","text":"claude --dangerously-skip-permissions"}')" "Blocked"
check "escape sequence rejected" "$(call send_text '{"session":"sh","text":"ls\u001b[A"}')" "control characters"
check "normal command still works" "$(call send_text '{"session":"sh","text":"echo sec-ok-7"}')" '\\"ok\\": true'
sleep 0.5; check "output marked untrusted" "$(call read_output '{"session":"sh","lines":10}')" "untrusted"

tmux new-session -d -s tb-relay "sleep 60"
check "bridge session hidden from list" "$(call list_sessions '{}')" "sessions"
nocheck "tb-relay not listed" "$(call list_sessions '{}')" "tb-relay"
check "bridge session cannot be read" "$(call read_output '{"session":"tb-relay"}')" "Terminal Bridge itself"
nocheck "relay log has no connector secret" "$(cat $T/relay.log)" "$CS"
echo "$pass passed, $fail failed"; [ $fail -eq 0 ]
