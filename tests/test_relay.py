"""Relay: connector secret, approval tokens (single use, expiry, binding, PIN, lockout), rate limit, robustness."""
import asyncio, hashlib, importlib, json, re, sys, time
import pytest
from aiohttp.test_utils import TestClient, TestServer

SECRET, AGENT = "conn-secret-for-tests-0123456789", "agent-token-for-tests"


def load_relay(monkeypatch, **env):
    base = {"BRIDGE_AGENT_TOKEN_SHA256": hashlib.sha256(AGENT.encode()).hexdigest(),
            "BRIDGE_CONNECTOR_SECRET_SHA256": hashlib.sha256(SECRET.encode()).hexdigest(),
            "BRIDGE_PUBLIC_URL": "http://127.0.0.1:8787", "BRIDGE_PUSH_URL": "", "BRIDGE_APPROVAL_PIN_HASH": "",
            "BRIDGE_RATE_PER_MIN": "1000", "BRIDGE_APPROVAL_VIA": ""}
    base.update(env)
    for k, v in base.items():
        monkeypatch.setenv(k, v)
    import relay
    relay = importlib.reload(relay)
    relay.S.approvals, relay.S.prompts, relay.S.events, relay.S.calls, relay.PinLock.fails = {}, {}, [], [], []
    return relay


class FakeAgent:
    def __init__(self, results):
        self.results, self.calls = results, []

    async def __call__(self, op, args, approved=False):
        self.calls.append((op, dict(args), approved))
        r = self.results(op, args, approved) if callable(self.results) else self.results
        return dict(r)


def risky_result(op, args, approved):
    if approved:
        return {"ok": True, "ran": op}
    return {"ok": False, "needs_approval": True, "reason": "recursive delete outside the project", "bind": "b1nd", "context": "rm -rf ~"}


async def _client(relay):
    c = TestClient(TestServer(relay.app()))
    await c.start_server()
    return c


async def mcp_call(c, name, args):
    r = await c.post(f"/mcp/{SECRET}", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    return (await r.json())["result"]["content"][0]["text"]


def link(text):
    m = re.search(r"/approve/(\w+)\?k=([\w-]+)", text)
    return m.group(1), m.group(2)


def test_wrong_secret_and_tools_list(monkeypatch):
    relay = load_relay(monkeypatch)

    async def go():
        c = await _client(relay)
        try:
            assert (await c.post("/mcp/wrong", json={})).status == 404
            r = await (await c.post(f"/mcp/{SECRET}", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})).json()
            tools = {t["name"]: t["description"] for t in r["result"]["tools"]}
            assert "untrusted" in tools["read_output"] and "approval" in tools["press_key"] and "approval" in tools["new_session"]
            init = await (await c.post(f"/mcp/{SECRET}", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})).json()
            assert "untrusted" in init["result"]["instructions"] and init["result"]["serverInfo"]["version"] == relay.__version__
            bad = await c.post(f"/mcp/{SECRET}", json=[1, "x"])
            assert bad.status == 200 and all("error" in x for x in await bad.json())
        finally:
            await c.close()
    asyncio.run(go())


def test_approval_flow_single_use_and_bound(monkeypatch):
    relay = load_relay(monkeypatch)
    fa = FakeAgent(risky_result)
    monkeypatch.setattr(relay, "call_agent", fa)

    async def go():
        c = await _client(relay)
        try:
            text = await mcp_call(c, "press_key", {"session": "r", "key": "1", "_approval_bind": "attacker"})
            assert "Blocked for safety" in text
            aid, k = link(text)
            assert len(k) >= 32 and fa.calls[0][1] == {"session": "r", "key": "1"}        # "_" fields from the AI are dropped
            assert relay.S.approvals[aid]["args"]["_approval_bind"] == "b1nd"
            assert "Still waiting" in await mcp_call(c, "approval_status", {"approval_id": aid})
            assert (await c.get(f"/approve/{aid}?k=wrong")).status == 404
            page = await c.get(f"/approve/{aid}?k={k}")
            body = await page.text()
            assert page.status == 200 and "rm -rf ~" in body and page.headers["X-Frame-Options"] == "DENY"
            assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
            assert (await c.post(f"/approve/{aid}", data={"k": "wrong", "d": "approve"})).status == 404
            assert (await c.post(f"/approve/{aid}", data={"k": k, "d": "approve"})).status == 200
            assert (await c.post(f"/approve/{aid}", data={"k": k, "d": "approve"})).status == 404   # page is single use
            res = json.loads(await mcp_call(c, "approval_status", {"approval_id": aid}))
            assert res["ok"] and fa.calls[-1] == ("press_key", {"session": "r", "key": "1", "_approval_bind": "b1nd"}, True)
            assert "already used" in await mcp_call(c, "approval_status", {"approval_id": aid})
        finally:
            await c.close()
    asyncio.run(go())


def test_approval_expiry_and_deny(monkeypatch):
    relay = load_relay(monkeypatch)
    monkeypatch.setattr(relay, "call_agent", FakeAgent(risky_result))

    async def go():
        c = await _client(relay)
        try:
            aid, k = link(await mcp_call(c, "send_text", {"session": "s", "text": "rm -rf ~"}))
            relay.S.approvals[aid]["created"] -= relay.APPROVAL_TTL + 1
            assert (await c.get(f"/approve/{aid}?k={k}")).status == 404
            assert "expired" in await mcp_call(c, "approval_status", {"approval_id": aid})
            aid, k = link(await mcp_call(c, "send_text", {"session": "s", "text": "rm -rf ~"}))
            await c.post(f"/approve/{aid}", data={"k": k, "d": "deny"})
            assert "denied" in await mcp_call(c, "approval_status", {"approval_id": aid})
        finally:
            await c.close()
    asyncio.run(go())


def test_pin_required_and_lockout(monkeypatch):
    import tbridge
    relay = load_relay(monkeypatch, BRIDGE_APPROVAL_PIN_HASH=tbridge.make_pin_hash("4711", iterations=1000))
    monkeypatch.setattr(relay, "call_agent", FakeAgent(risky_result))

    async def go():
        c = await _client(relay)
        try:
            text = await mcp_call(c, "send_text", {"session": "s", "text": "rm -rf ~"})
            assert "PIN" in text
            aid, k = link(text)
            assert "name=pin" in await (await c.get(f"/approve/{aid}?k={k}")).text()
            assert (await c.post(f"/approve/{aid}", data={"k": k, "d": "approve"})).status == 403
            assert (await c.post(f"/approve/{aid}", data={"k": k, "d": "approve", "pin": "0000"})).status == 403
            assert (await c.post(f"/approve/{aid}", data={"k": k, "d": "approve", "pin": "1234"})).status == 403
            assert relay.S.approvals[aid]["status"] == "denied"                           # 3 wrong PINs kill the request
            aid, k = link(await mcp_call(c, "send_text", {"session": "s", "text": "rm -rf ~"}))
            assert (await c.post(f"/approve/{aid}", data={"k": k, "d": "approve", "pin": "4711"})).status == 200
            assert relay.S.approvals[aid]["status"] == "approved"
            relay.PinLock.fails = [time.time()] * 10                                       # global brake
            aid, k = link(await mcp_call(c, "send_text", {"session": "s", "text": "rm -rf ~"}))
            assert (await c.post(f"/approve/{aid}", data={"k": k, "d": "approve", "pin": "4711"})).status == 429
        finally:
            await c.close()
    asyncio.run(go())


def test_pin_hash_format():
    import tbridge, relay
    h = tbridge.make_pin_hash("123456", iterations=1000)
    assert h.startswith("pbkdf2_sha256$1000$") and "123456" not in h


def test_rate_limit_and_pending_cap(monkeypatch):
    relay = load_relay(monkeypatch, BRIDGE_RATE_PER_MIN="5")
    monkeypatch.setattr(relay, "call_agent", FakeAgent(risky_result))

    async def go():
        c = await _client(relay)
        try:
            out = [await mcp_call(c, "list_sessions", {}) for _ in range(6)]
            assert "Too many calls" in out[-1]
        finally:
            await c.close()
    asyncio.run(go())
    relay = load_relay(monkeypatch)
    monkeypatch.setattr(relay, "call_agent", FakeAgent(risky_result))

    async def go2():
        c = await _client(relay)
        try:
            out = [await mcp_call(c, "send_text", {"session": "s", "text": "rm -rf ~"}) for _ in range(relay.MAX_PENDING_APPROVALS + 1)]
            assert "Too many open approval" in out[-1]
        finally:
            await c.close()
    asyncio.run(go2())


def test_unknown_tool_not_forwarded(monkeypatch):
    relay = load_relay(monkeypatch)
    fa = FakeAgent({"ok": True})
    monkeypatch.setattr(relay, "call_agent", fa)

    async def go():
        c = await _client(relay)
        try:
            assert "Unknown tool" in await mcp_call(c, "answer", {"session": "x", "key": "1"})
            assert fa.calls == []
        finally:
            await c.close()
    asyncio.run(go())


def test_one_tap_answer_with_pin_for_risky(monkeypatch):
    import tbridge
    relay = load_relay(monkeypatch, BRIDGE_APPROVAL_PIN_HASH=tbridge.make_pin_hash("4711", iterations=1000))
    fa = FakeAgent(lambda op, a, ap: {"ok": True} if ap else {"ok": False, "needs_approval": True, "reason": "x", "bind": "pb"})
    monkeypatch.setattr(relay, "call_agent", fa)

    async def go():
        c = await _client(relay)
        try:
            await relay.on_event({"event": "prompt", "session": "r", "question": "Proceed?", "options": [["1", "Yes"], ["3", "No"]],
                                  "hash": "h1", "context": "rm -rf ~", "risky": "recursive delete"})
            pid = next(iter(relay.S.prompts))
            k = "known"; relay.S.prompts[pid]["key_hash"] = relay.sha(k)
            page = await (await c.get(f"/answer/{pid}?k={k}")).text()
            assert "Careful" in page and "name=pin" in page
            assert (await c.post(f"/answer/{pid}", data={"k": k, "choice": "1"})).status == 403
            r = await c.post(f"/answer/{pid}", data={"k": k, "choice": "1", "pin": "4711"})
            assert "keeps going" in await r.text()
            assert fa.calls[-1] == ("answer", {"session": "r", "key": "1", "prompt_hash": "h1", "_approval_bind": "pb"}, True)
        finally:
            await c.close()
    asyncio.run(go())


def test_agent_ws_rejects_bad_token(monkeypatch):
    relay = load_relay(monkeypatch)

    async def go():
        c = await _client(relay)
        try:
            ws = await c.ws_connect("/agent")
            await ws.send_json({"type": "hello", "token": "wrong"})
            msg = await ws.receive_json()
            assert msg["error"] == "unauthorized"
            ws = await c.ws_connect("/agent")
            await ws.send_json({"type": "hello", "token": AGENT})
            assert (await ws.receive_json())["type"] == "welcome"
            await ws.close()
        finally:
            await c.close()
    asyncio.run(go())


def test_approval_via_push_hides_link_from_chat(monkeypatch):
    relay = load_relay(monkeypatch, BRIDGE_PUSH_URL="https://ntfy.example/topic", BRIDGE_PUBLIC_URL="https://bridge.example", BRIDGE_APPROVAL_VIA="push")
    monkeypatch.setattr(relay, "call_agent", FakeAgent(risky_result))
    pushed = []

    async def fake_push(title, body, click=""):
        pushed.append(click)
    monkeypatch.setattr(relay, "push", fake_push)

    async def go():
        c = await _client(relay)
        try:
            text = await mcp_call(c, "send_text", {"session": "s", "text": "rm -rf ~"})
            assert "/approve/" not in text and "phone" in text
            assert pushed and "/approve/" in pushed[0]
        finally:
            await c.close()
    asyncio.run(go())


def test_cross_site_origin_rejected(monkeypatch):
    relay = load_relay(monkeypatch)

    async def go():
        c = await _client(relay)
        try:
            body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
            assert (await c.post(f"/mcp/{SECRET}", json=body, headers={"Origin": "https://evil.example"})).status == 403
            assert (await c.post(f"/mcp/{SECRET}", json=body, headers={"Origin": "http://127.0.0.1:8787"})).status == 200
            assert (await c.post(f"/mcp/{SECRET}", json=body)).status == 200
        finally:
            await c.close()
    asyncio.run(go())
