#!/usr/bin/env python3
"""Terminal Bridge relay.

Lets any chat AI that supports MCP connectors (Claude, ChatGPT) drive tmux
sessions on your own computer. Your computer connects OUT to this relay, so
no open ports, no tunnels and no SSH on your machine.

Secrets are never stored in plain text: the relay only knows SHA-256 hashes
of the agent token and the connector secret (env vars, e.g. from Secret Manager).

Free core by Genzlabs (https://genzlabs.de). MIT.
"""
import asyncio, hashlib, hmac, html, json, os, secrets, time, uuid
from aiohttp import web, WSMsgType

AGENT_HASH = os.environ.get("BRIDGE_AGENT_TOKEN_SHA256", "")
CONNECTOR_HASH = os.environ.get("BRIDGE_CONNECTOR_SECRET_SHA256", "")
PUBLIC_URL = os.environ.get("BRIDGE_PUBLIC_URL", "http://127.0.0.1:8787").rstrip("/")
RPC_TIMEOUT = float(os.environ.get("BRIDGE_RPC_TIMEOUT", "25"))
PUSH_URL = os.environ.get("BRIDGE_PUSH_URL", "")   # e.g. https://ntfy.sh/<long-random-topic> (keep it secret)
ANSWER_TTL = 3600
APPROVAL_TTL = 300

def sha(s: str) -> str: return hashlib.sha256(s.encode()).hexdigest()
def same(a: str, b: str) -> bool: return bool(a) and bool(b) and hmac.compare_digest(a, b)

class State:
    agent = None                 # active agent websocket
    pending: dict = {}           # rpc id -> future
    approvals: dict = {}         # approval id -> {key, op, args, created, status}
    prompts: dict = {}           # prompt id -> {session, question, options, hash, key_hash, created}
    events: list = []            # recent events for the chat (idle / auto answered)
S = State()

TOOLS = [
    {"name": "list_sessions", "description": "List the tmux sessions on the user's computer (name, windows, attached, last activity).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "new_session", "description": "Start a new tmux session in an allowed project folder, optionally running a first command (for example 'claude').",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}, "cwd": {"type": "string"}, "command": {"type": "string"}}, "required": ["name", "cwd"]}},
    {"name": "send_text", "description": "Type text into a session (like pasting a prompt or a command) and press Enter by default. Risky commands need the user's approval through a link.",
     "inputSchema": {"type": "object", "properties": {"session": {"type": "string"}, "text": {"type": "string"}, "enter": {"type": "boolean", "default": True}}, "required": ["session", "text"]}},
    {"name": "press_key", "description": "Press one key in a session: Enter, Escape, C-c, Up, Down, Tab, or a single digit/letter (to answer a prompt like 1/2/y/n).",
     "inputSchema": {"type": "object", "properties": {"session": {"type": "string"}, "key": {"type": "string"}}, "required": ["session", "key"]}},
    {"name": "read_output", "description": "Read the last lines of a session's screen.",
     "inputSchema": {"type": "object", "properties": {"session": {"type": "string"}, "lines": {"type": "integer", "default": 60}}, "required": ["session"]}},
    {"name": "show_on_screen", "description": "Open the session in a visible Terminal window on the computer, so the user sees it when they are back.",
     "inputSchema": {"type": "object", "properties": {"session": {"type": "string"}}, "required": ["session"]}},
    {"name": "open_app", "description": "Open or bring forward an allowed app on the user's Mac (e.g. 'RobloxStudio', 'Terminal', 'Claude'), optionally with a file or folder inside the allowed folders.",
     "inputSchema": {"type": "object", "properties": {"app": {"type": "string"}, "path": {"type": "string"}}, "required": ["app"]}},
    {"name": "running_apps", "description": "List which apps are currently running on the Mac, plus the allow-list for open_app.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "terminal_windows", "description": "List the titles of open macOS Terminal windows. They are read-only; control goes through tmux sessions (new_session).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "pending_prompts", "description": "List sessions that are stuck waiting for an answer (Claude Code permission prompts, yes/no questions) with their options.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "answer_prompt", "description": "Answer a waiting prompt with one of its options (e.g. '1' for Yes). Prompts that contain risky commands need the user's approval link.",
     "inputSchema": {"type": "object", "properties": {"session": {"type": "string"}, "key": {"type": "string"}, "prompt_hash": {"type": "string"}}, "required": ["session", "key"]}},
    {"name": "recent_events", "description": "What happened while nobody was looking: sessions that finished and went idle, prompts that were answered by your rules.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "approval_status", "description": "Check whether the user approved a pending risky action, and run it if approved.",
     "inputSchema": {"type": "object", "properties": {"approval_id": {"type": "string"}}, "required": ["approval_id"]}},
]

async def call_agent(op: str, args: dict, approved: bool = False) -> dict:
    ws = S.agent
    if ws is None or ws.closed:
        return {"ok": False, "error": "Your computer is not connected. Start the agent (terminal-bridge agent) or wake the computer."}
    rid = uuid.uuid4().hex
    fut = asyncio.get_running_loop().create_future()
    S.pending[rid] = fut
    await ws.send_json({"type": "rpc", "id": rid, "op": op, "args": args, "approved": approved})
    try:
        return await asyncio.wait_for(fut, RPC_TIMEOUT)
    except asyncio.TimeoutError:
        return {"ok": False, "error": "The computer did not answer in time."}
    finally:
        S.pending.pop(rid, None)

def new_approval(op: str, args: dict, reason: str) -> dict:
    aid, key = uuid.uuid4().hex[:12], secrets.token_urlsafe(16)
    S.approvals[aid] = {"key_hash": sha(key), "op": op, "args": args, "created": time.time(), "status": "pending", "reason": reason}
    return {"approval_id": aid, "url": f"{PUBLIC_URL}/approve/{aid}?k={key}"}

async def run_tool(name: str, args: dict) -> str:
    if name == "approval_status":
        a = S.approvals.get(args.get("approval_id", ""))
        if not a or time.time() - a["created"] > APPROVAL_TTL:
            return "No such approval, or it expired (5 minutes). Ask again."
        if a["status"] == "pending":
            return "Still waiting for the user to tap Approve."
        if a["status"] == "denied":
            return "The user denied this action. Do not retry it."
        if a["status"] == "approved":
            a["status"] = "used"
            r = await call_agent(a["op"], a["args"], approved=True)
            return json.dumps(r, ensure_ascii=False)
        return "This approval was already used."
    if name == "pending_prompts":
        return json.dumps(await call_agent("pending_prompts", {}), ensure_ascii=False)
    if name == "recent_events":
        return json.dumps({"events": S.events[-20:]}, ensure_ascii=False)
    if name == "answer_prompt":
        r = await call_agent("answer", args)
        if r.get("needs_approval"):
            ap = new_approval("answer", args, r.get("reason", "risky prompt"))
            return (f"Blocked for safety: {r.get('reason')}. Show the user this link to approve: {ap['url']} "
                    f"Then call approval_status with approval_id {ap['approval_id']}.")
        return json.dumps(r, ensure_ascii=False)
    r = await call_agent(name, args)
    if r.get("needs_approval"):
        ap = new_approval(name, args, r.get("reason", "risky action"))
        return (f"Blocked for safety: {r.get('reason')}. The user must approve it themselves. "
                f"Show the user this link and ask them to open it and tap Approve: {ap['url']} "
                f"Then call approval_status with approval_id {ap['approval_id']}.")
    return json.dumps(r, ensure_ascii=False)

# ---------- MCP (Streamable HTTP, JSON responses) ----------
async def mcp(request: web.Request):
    if not same(sha(request.match_info.get("secret", "")), CONNECTOR_HASH):
        return web.Response(status=404)
    if request.method == "GET":
        return web.Response(status=405)
    try:
        msg = await request.json()
    except Exception:
        return web.json_response({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}, status=400)
    batch = msg if isinstance(msg, list) else [msg]
    out = []
    for m in batch:
        mid, method, params = m.get("id"), m.get("method"), m.get("params") or {}
        if mid is None:              # notification
            continue
        if method == "initialize":
            res = {"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": "terminal-bridge", "version": "0.2.0"},
                   "instructions": "Drive tmux sessions on the user's own computer. Read output after sending text. Never try to bypass approvals."}
        elif method == "ping":
            res = {}
        elif method == "tools/list":
            res = {"tools": TOOLS}
        elif method == "tools/call":
            text = await run_tool(params.get("name", ""), params.get("arguments") or {})
            res = {"content": [{"type": "text", "text": text}], "isError": text.startswith('{"ok": false')}
        else:
            out.append({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Unknown method {method}"}})
            continue
        out.append({"jsonrpc": "2.0", "id": mid, "result": res})
    if not out:
        return web.Response(status=202)
    return web.json_response(out if isinstance(msg, list) else out[0])

# ---------- approvals (the human taps a link) ----------
PAGE = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1"><title>Terminal Bridge</title>
<body style="font-family:system-ui;background:#0d1117;color:#e6edf3;padding:24px;max-width:520px;margin:auto">
<h2>Approve this action?</h2><p style="color:#ff9b6a">{reason}</p>
<pre style="background:#161b22;padding:12px;border-radius:8px;white-space:pre-wrap">{what}</pre>
<form method=post><input type=hidden name=k value="{k}">
<button name=d value=approve style="background:#2ea043;color:#fff;border:0;padding:14px 22px;border-radius:10px;font-size:18px">Approve</button>
<button name=d value=deny style="background:#30363d;color:#fff;border:0;padding:14px 22px;border-radius:10px;font-size:18px;margin-left:8px">Deny</button>
</form><p style="color:#8b949e">Expires 5 minutes after it was requested.</p></body>"""

async def approve(request: web.Request):
    aid = request.match_info["aid"]
    a = S.approvals.get(aid)
    k = request.query.get("k", "") if request.method == "GET" else (await request.post()).get("k", "")
    if not a or not same(sha(k), a["key_hash"]) or time.time() - a["created"] > APPROVAL_TTL or a["status"] != "pending":
        return web.Response(text="Not found or expired.", status=404)
    if request.method == "POST":
        d = (await request.post()).get("d")
        a["status"] = "approved" if d == "approve" else "denied"
        return web.Response(text=f"{a['status'].capitalize()}. You can go back to the chat.", content_type="text/plain")
    what = html.escape(json.dumps({"op": a["op"], **a["args"]}, ensure_ascii=False, indent=1))
    return web.Response(text=PAGE.format(reason=html.escape(a["reason"]), what=what, k=html.escape(k)), content_type="text/html",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

# ---------- push + one-tap answers ----------
async def push(title: str, body: str, click: str = ""):
    if not PUSH_URL:
        return
    import aiohttp
    headers = {"Title": title.encode("utf-8").decode("latin-1", "ignore")[:120], "Priority": "high", "Tags": "computer"}
    if click:
        headers["Click"] = click
    try:
        async with aiohttp.ClientSession() as cs:
            await cs.post(PUSH_URL, data=body.encode()[:1000], headers=headers, timeout=aiohttp.ClientTimeout(total=8))
    except Exception:
        pass

async def on_event(d: dict):
    ev, sess = d.get("event"), str(d.get("session", ""))[:40]
    if ev == "prompt":
        pid, key = uuid.uuid4().hex[:12], secrets.token_urlsafe(16)
        S.prompts[pid] = {"session": sess, "question": d.get("question", ""), "options": d.get("options", []),
                          "hash": d.get("hash", ""), "context": d.get("context", "")[-900:], "key_hash": sha(key), "created": time.time()}
        await push(f"{sess}: waiting for you", d.get("question", "A session needs an answer")[:140], f"{PUBLIC_URL}/answer/{pid}?k={key}")
    elif ev == "idle":
        S.events.append({"t": time.strftime("%H:%M"), "session": sess, "event": "finished / idle", "last": d.get("last_lines", "")[-200:]})
        await push(f"{sess}: done, ready for the next prompt", d.get("last_lines", "")[-200:])
    elif ev == "auto_answered":
        S.events.append({"t": time.strftime("%H:%M"), "session": sess, "event": f"auto answered {d.get('key')}", "question": d.get("question", "")})
    S.events[:] = S.events[-50:]

ANSWER_PAGE = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1"><title>Terminal Bridge</title>
<body style="font-family:system-ui;background:#0d1117;color:#e6edf3;padding:20px;max-width:560px;margin:auto">
<p style="color:#8b949e;margin:0">Session <b style="color:#ff9b6a">{session}</b> is waiting</p>
<h2 style="margin:8px 0 14px">{question}</h2>
<pre style="background:#161b22;padding:12px;border-radius:10px;white-space:pre-wrap;font-size:13px;color:#c9d1d9">{context}</pre>
<form method=post><input type=hidden name=k value="{k}">{buttons}</form>
<p style="color:#8b949e">Link works once and expires after 60 minutes.</p></body>"""

async def answer_page(request: web.Request):
    pid = request.match_info["pid"]
    p = S.prompts.get(pid)
    form = await request.post() if request.method == "POST" else {}
    k = form.get("k", "") if request.method == "POST" else request.query.get("k", "")
    if not p or not same(sha(k), p["key_hash"]) or time.time() - p["created"] > ANSWER_TTL:
        return web.Response(text="Not found, expired or already answered.", status=404)
    if request.method == "POST":
        choice = form.get("choice", "")
        r = await call_agent("answer", {"session": p["session"], "key": choice, "prompt_hash": p["hash"]})
        if r.get("needs_approval"):
            r = await call_agent("answer", {"session": p["session"], "key": choice, "prompt_hash": p["hash"]}, approved=True)
        S.prompts.pop(pid, None)
        msg = "Sent. Your session keeps going." if r.get("ok") else f"Not sent: {r.get('error')}"
        return web.Response(text=msg, content_type="text/plain")
    colors = {"1": "#2ea043", "y": "#2ea043"}
    buttons = "".join(f'<button name=choice value="{html.escape(o[0])}" style="display:block;width:100%;text-align:left;margin:8px 0;padding:14px;border:0;border-radius:10px;font-size:17px;background:{colors.get(o[0], "#30363d")};color:#fff">{html.escape(o[0])}. {html.escape(o[1])}</button>' for o in p["options"])
    return web.Response(text=ANSWER_PAGE.format(session=html.escape(p["session"]), question=html.escape(p["question"]),
                        context=html.escape(p["context"]), k=html.escape(k), buttons=buttons), content_type="text/html",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

# ---------- agent websocket ----------
async def agent_ws(request: web.Request):
    ws = web.WebSocketResponse(heartbeat=20, max_msg_size=2_000_000)
    await ws.prepare(request)
    try:
        hello = await asyncio.wait_for(ws.receive_json(), 10)
    except Exception:
        await ws.close(); return ws
    if hello.get("type") != "hello" or not same(sha(str(hello.get("token", ""))), AGENT_HASH):
        await ws.send_json({"type": "error", "error": "unauthorized"}); await ws.close(); return ws
    if S.agent is not None and not S.agent.closed:
        await S.agent.close()
    S.agent = ws
    await ws.send_json({"type": "welcome"})
    async for m in ws:
        if m.type != WSMsgType.TEXT:
            continue
        try:
            d = json.loads(m.data)
        except Exception:
            continue
        if d.get("type") == "event":
            await on_event(d)
            continue
        if d.get("type") == "result" and d.get("id") in S.pending:
            fut = S.pending[d["id"]]
            if not fut.done():
                fut.set_result(d.get("result") or {})
    if S.agent is ws:
        S.agent = None
    return ws

async def health(_):
    return web.json_response({"ok": True, "agent_connected": S.agent is not None and not S.agent.closed})

def app() -> web.Application:
    if not AGENT_HASH or not CONNECTOR_HASH:
        raise SystemExit("Set BRIDGE_AGENT_TOKEN_SHA256 and BRIDGE_CONNECTOR_SECRET_SHA256 (see README).")
    a = web.Application(client_max_size=2_000_000)
    a.router.add_route("*", "/mcp/{secret}", mcp)
    a.router.add_route("*", "/approve/{aid}", approve)
    a.router.add_route("*", "/answer/{pid}", answer_page)
    a.router.add_get("/agent", agent_ws)
    a.router.add_get("/healthz", health)
    return a

if __name__ == "__main__":
    web.run_app(app(), host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8787")))
