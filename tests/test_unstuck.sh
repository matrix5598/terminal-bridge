#!/bin/bash
# E2E: a session hits a permission prompt -> phone push with one-tap link -> tap "1" -> session continues -> "done" push.
set -e
cd "$(dirname "$0")/.."
T=$(mktemp -d); mkdir -p "$T/dev/app" "$T/home/.terminal-bridge"
AT=$(python3 -c "import secrets;print(secrets.token_urlsafe(32))"); CS=$(python3 -c "import secrets;print(secrets.token_urlsafe(24))")
echo "{\"allowed_roots\":[\"$T/dev\"],\"relay\":\"ws://127.0.0.1:8798/agent\"}" > "$T/home/.terminal-bridge/config.json"
echo '{"idle_seconds": 4, "min_active_seconds": 1, "poll_seconds": 1}' > "$T/home/.terminal-bridge/rules.json"
export TMUX_TMPDIR="$T"
python3 tests/mock_push.py "$T/push.log" 8797 & MP=$!
BRIDGE_AGENT_TOKEN_SHA256=$(printf %s "$AT" | sha256sum | cut -d' ' -f1) BRIDGE_CONNECTOR_SECRET_SHA256=$(printf %s "$CS" | sha256sum | cut -d' ' -f1) \
  BRIDGE_PUBLIC_URL=http://127.0.0.1:8798 BRIDGE_PUSH_URL=http://127.0.0.1:8797/topic PORT=8798 python3 relay.py > "$T/relay.log" 2>&1 & RP=$!
sleep 1
HOME="$T/home" BRIDGE_AGENT_TOKEN="$AT" python3 agent.py > "$T/agent.log" 2>&1 & AP=$!
trap 'kill $RP $AP $MP 2>/dev/null; tmux kill-server 2>/dev/null; rm -rf "$T"' EXIT
sleep 1.5
pass=0; fail=0
check(){ if echo "$2" | grep -q -- "$3"; then echo "PASS $1"; pass=$((pass+1)); else echo "FAIL $1: $2"; fail=$((fail+1)); fi; }
call(){ curl -s -X POST "http://127.0.0.1:8798/mcp/$CS" -H 'content-type: application/json' -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\",\"params\":{\"name\":\"$1\",\"arguments\":$2}}"; }
tmux new-session -d -s shop -c "$T/dev/app" -x 120 -y 40 "python3 $(pwd)/tests/fake_claude.py 'npm test'; sleep 30"
sleep 4
touch $T/push.log; check "push sent when stuck" "$(cat $T/push.log 2>/dev/null)" "shop: waiting for you"
check "push has one-tap link" "$(cat $T/push.log)" "/answer/"
check "chat sees pending prompt" "$(call pending_prompts '{}')" "proceed"
URL=$(grep -o '"click": "[^"]*' $T/push.log | head -1 | cut -d'"' -f4); PID=$(echo "$URL" | sed 's#.*/answer/##; s#?.*##'); K=$(echo "$URL" | sed 's#.*k=##')
check "answer page shows options" "$(curl -s "$URL")" "1. Yes"
check "wrong key rejected" "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:8798/answer/$PID?k=wrong")" "404"
check "tap Yes" "$(curl -s -X POST "http://127.0.0.1:8798/answer/$PID" -d "k=$K&choice=1")" "keeps going"
check "link single use" "$(curl -s -o /dev/null -w '%{http_code}' "$URL")" "404"
sleep 4
check "session continued" "$(tmux capture-pane -p -t =shop:)" "12 tests passed"
sleep 6
check "done push after idle" "$(cat $T/push.log)" "shop: done"
check "only one push per question" "$(grep -c "shop: waiting" $T/push.log)" "^1$"
check "chat sees what happened" "$(call recent_events '{}')" "finished"
tmux new-session -d -s risky -c "$T/dev/app" -x 120 -y 40 "python3 $(pwd)/tests/fake_claude.py 'rm -rf ~'; sleep 30"
sleep 4
check "AI cannot approve risky prompt" "$(call answer_prompt '{"session":"risky","key":"1"}')" "approve"
check "risky prompt still waiting" "$(tmux capture-pane -p -t =risky:)" "Do you want to proceed"
echo "$pass passed, $fail failed"; [ $fail -eq 0 ]
