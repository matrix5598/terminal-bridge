#!/usr/bin/env python3
"""Terminal Bridge agent: runs on your computer, connects OUT to your relay and
drives tmux sessions for your chat AI. No open ports.

Token lookup order: macOS Keychain (service 'terminal-bridge'), env BRIDGE_AGENT_TOKEN,
~/.terminal-bridge/token (must be chmod 600). Kill switch: touch ~/.terminal-bridge/PAUSE

Free core by Genzlabs (https://genzlabs.de). MIT.
"""
import asyncio, json, os, re, shlex, stat, subprocess, sys, time
from pathlib import Path
import websockets
sys.path.insert(0, str(Path(__file__).parent))
from guard import check as risky
from watcher import Watch, detect_prompt, rule_answer, load_rules

HOME = Path.home() / ".terminal-bridge"
CFG = HOME / "config.json"
AUDIT = HOME / "audit.log"
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
KEYS = {"Enter", "Escape", "C-c", "Up", "Down", "Left", "Right", "Tab", "BSpace"}

def load_cfg() -> dict:
    c = {"relay": os.environ.get("BRIDGE_RELAY", "ws://127.0.0.1:8787/agent"),
         "allowed_roots": [str(Path.home() / "dev")], "max_text": 8000}
    if CFG.exists():
        c.update(json.loads(CFG.read_text()))
    c["allowed_roots"] = [str(Path(os.path.expanduser(p)).resolve()) for p in c["allowed_roots"]]
    return c

def token() -> str:
    if sys.platform == "darwin":
        r = subprocess.run(["security", "find-generic-password", "-s", "terminal-bridge", "-w"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    if os.environ.get("BRIDGE_AGENT_TOKEN"):
        return os.environ["BRIDGE_AGENT_TOKEN"]
    f = HOME / "token"
    if f.exists():
        if f.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise SystemExit(f"{f} is readable by others. Run: chmod 600 {f}")
        return f.read_text().strip()
    raise SystemExit("No agent token. Run: terminal-bridge setup")

def audit(op: str, args: dict, note: str = ""):
    HOME.mkdir(parents=True, exist_ok=True)
    short = {k: (str(v)[:200]) for k, v in args.items()}
    with AUDIT.open("a") as f:
        f.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "op": op, "args": short, "note": note}, ensure_ascii=False) + "\n")

def tmux(*a: str) -> subprocess.CompletedProcess:
    return subprocess.run(["tmux", *a], capture_output=True, text=True, timeout=10)

def has(session: str) -> bool:
    return NAME_RE.match(session or "") is not None and tmux("has-session", "-t", f"={session}").returncode == 0

def op_list(cfg, a):
    r = tmux("list-sessions", "-F", "#{session_name}|#{session_windows}|#{session_attached}|#{session_activity}|#{pane_current_path}")
    if r.returncode != 0:
        return {"ok": True, "sessions": []}
    out = []
    for line in r.stdout.strip().splitlines():
        n, w, att, act, path = (line.split("|") + ["", "", "", "", ""])[:5]
        out.append({"name": n, "windows": int(w or 0), "attached": att != "0",
                    "idle_seconds": int(time.time()) - int(act or 0), "cwd": path})
    return {"ok": True, "sessions": out}

def op_new(cfg, a):
    name, cwd, cmd = a.get("name", ""), os.path.expanduser(a.get("cwd", "")), a.get("command") or ""
    if not NAME_RE.match(name):
        return {"ok": False, "error": "Session name: letters, digits, . _ - only (max 40)."}
    real = str(Path(cwd).resolve())
    if not any(real == r or real.startswith(r + os.sep) for r in cfg["allowed_roots"]):
        return {"ok": False, "error": f"Folder not allowed. Allowed: {', '.join(cfg['allowed_roots'])}"}
    if not Path(real).is_dir():
        return {"ok": False, "error": "Folder does not exist."}
    if has(name):
        return {"ok": False, "error": "A session with this name already exists."}
    r = tmux("new-session", "-d", "-s", name, "-c", real, "-x", "200", "-y", "50")
    if r.returncode != 0:
        return {"ok": False, "error": r.stderr.strip()}
    if cmd:
        tmux("send-keys", "-t", f"={name}:", "-l", cmd); tmux("send-keys", "-t", f"={name}:", "Enter")
    return {"ok": True, "session": name, "cwd": real, "started": cmd or None}

def op_send(cfg, a, approved=False):
    s, text, enter = a.get("session", ""), str(a.get("text", "")), a.get("enter", True)
    if not has(s):
        return {"ok": False, "error": f"No session '{s}'. Use list_sessions or new_session."}
    if len(text) > cfg["max_text"]:
        return {"ok": False, "error": f"Text longer than {cfg['max_text']} characters."}
    why = risky(text)
    if why and not approved:
        return {"ok": False, "needs_approval": True, "reason": why}
    for i, chunk in enumerate(text.split("\n")):
        if i:
            tmux("send-keys", "-t", f"={s}:", "S-Enter" if a.get("multiline_soft") else "Enter")
        if chunk:
            tmux("send-keys", "-t", f"={s}:", "-l", chunk)
    if enter:
        tmux("send-keys", "-t", f"={s}:", "Enter")
    return {"ok": True, "sent_chars": len(text), "enter": bool(enter)}

def op_key(cfg, a):
    s, k = a.get("session", ""), str(a.get("key", ""))
    if not has(s):
        return {"ok": False, "error": f"No session '{s}'."}
    if k not in KEYS and not re.fullmatch(r"[A-Za-z0-9]", k):
        return {"ok": False, "error": f"Key not allowed. Use one of {sorted(KEYS)} or one letter/digit."}
    tmux("send-keys", "-t", f"={s}:", k)
    return {"ok": True, "key": k}

def op_read(cfg, a):
    s, n = a.get("session", ""), max(5, min(int(a.get("lines", 60) or 60), 400))
    if not has(s):
        return {"ok": False, "error": f"No session '{s}'."}
    r = tmux("capture-pane", "-p", "-J", "-t", f"={s}:", "-S", f"-{n}")
    lines = r.stdout.rstrip("\n").splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    return {"ok": True, "session": s, "output": "\n".join(lines[-n:])}

def op_show(cfg, a):
    s = a.get("session", "")
    if not has(s):
        return {"ok": False, "error": f"No session '{s}'."}
    if sys.platform != "darwin":
        return {"ok": True, "note": "Not on macOS: attach with tmux attach -t " + s}
    script = f'tell application "Terminal" to do script "tmux attach -t {s}"\ntell application "Terminal" to activate'
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    return {"ok": r.returncode == 0, "error": r.stderr.strip() or None}

def op_answer(cfg, a, approved=False):
    s, key, ph = a.get("session", ""), str(a.get("key", "")), a.get("prompt_hash", "")
    if not has(s):
        return {"ok": False, "error": f"No session '{s}'."}
    r = tmux("capture-pane", "-p", "-J", "-t", f"={s}:", "-S", "-40")
    p = detect_prompt(r.stdout)
    if not p:
        return {"ok": False, "error": "The session is no longer waiting for an answer."}
    if ph and p["hash"] != ph:
        return {"ok": False, "error": "The question on screen changed. Read the session again."}
    if key not in [k for k, _ in p["options"]]:
        return {"ok": False, "error": f"Not an option here. Options: {p['options']}"}
    why = risky(p["context"])
    if why and not approved and key in ("1", "2", "y"):
        return {"ok": False, "needs_approval": True, "reason": f"the prompt contains a risky command ({why})"}
    tmux("send-keys", "-t", f"={s}:", key)
    if p["kind"] == "yesno":
        tmux("send-keys", "-t", f"={s}:", "Enter")
    return {"ok": True, "answered": key, "question": p["question"]}

def op_pending(cfg, a):
    out = []
    r = tmux("list-sessions", "-F", "#{session_name}")
    for name in (r.stdout.split() if r.returncode == 0 else []):
        c = tmux("capture-pane", "-p", "-J", "-t", f"={name}:", "-S", "-40")
        p = detect_prompt(c.stdout)
        if p:
            out.append({"session": name, "question": p["question"], "options": p["options"], "prompt_hash": p["hash"], "context": p["context"][-400:]})
    return {"ok": True, "waiting": out}

APP_RE = re.compile(r"^[A-Za-z0-9 ._-]{1,60}$")
DEFAULT_APPS = ["RobloxStudio", "Roblox Studio", "Terminal", "iTerm", "Claude", "Visual Studio Code", "Xcode", "Simulator", "Unity Hub", "Google Chrome", "Finder"]

def op_open_app(cfg, a):
    """Open (or bring forward) an allowed macOS app, optionally with a file or folder inside an allowed root."""
    app = str(a.get("app", "")).strip()
    allowed = cfg.get("allowed_apps") or DEFAULT_APPS
    if not APP_RE.match(app) or app not in allowed:
        return {"ok": False, "error": f"App not allowed. Allowed: {allowed}"}
    if sys.platform != "darwin":
        return {"ok": False, "error": "open_app works on macOS only."}
    cmd = ["open", "-a", app]
    path = a.get("path")
    if path:
        p = str(Path(os.path.expanduser(str(path))).resolve())
        if not any(p == r or p.startswith(r + os.sep) for r in cfg["allowed_roots"]):
            return {"ok": False, "error": "Path is outside the allowed folders."}
        cmd.append(p)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    return {"ok": r.returncode == 0, "opened": app, "error": r.stderr.strip() or None}

def op_apps(cfg, a):
    """Which allowed apps are running right now."""
    if sys.platform != "darwin":
        return {"ok": True, "running": []}
    r = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of every process whose background only is false'],
                       capture_output=True, text=True, timeout=10)
    names = [n.strip() for n in r.stdout.split(",") if n.strip()]
    return {"ok": r.returncode == 0, "running": names, "allowed": cfg.get("allowed_apps") or DEFAULT_APPS}

def op_terminal_windows(cfg, a):
    """List open macOS Terminal windows (title and working tab process). Plain Terminal windows are read-only for the bridge: use new_session for control."""
    if sys.platform != "darwin":
        return {"ok": True, "windows": []}
    script = 'set out to ""\ntell application "Terminal"\nrepeat with w in windows\nset out to out & (name of w) & "\n"\nend repeat\nend tell\nreturn out'
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=10)
    return {"ok": r.returncode == 0, "windows": [l for l in r.stdout.splitlines() if l.strip()],
            "note": "Only tmux sessions can be driven. Start or reuse one with new_session; show_on_screen opens it visibly."}

OPS = {"list_sessions": op_list, "answer": op_answer, "pending_prompts": op_pending, "new_session": op_new, "send_text": op_send, "press_key": op_key,
       "read_output": op_read, "show_on_screen": op_show,
       "open_app": op_open_app, "running_apps": op_apps, "terminal_windows": op_terminal_windows}

def handle(cfg, op, args, approved):
    if (HOME / "PAUSE").exists():
        return {"ok": False, "error": "Paused on the computer (remove ~/.terminal-bridge/PAUSE to resume)."}
    fn = OPS.get(op)
    if not fn:
        return {"ok": False, "error": f"Unknown op {op}"}
    try:
        res = fn(cfg, args, approved) if op in ("send_text", "answer") else fn(cfg, args)
    except Exception as e:
        res = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    audit(op, args, "approved" if approved else ("needs_approval" if res.get("needs_approval") else ("ok" if res.get("ok") else "error")))
    return res

async def watch_loop(ws, cfg):
    w = Watch()
    while True:
        rules = load_rules(HOME)
        try:
            if not (HOME / "PAUSE").exists():
                r = await asyncio.to_thread(tmux, "list-sessions", "-F", "#{session_name}")
                for name in (r.stdout.split() if r.returncode == 0 else []):
                    c = await asyncio.to_thread(tmux, "capture-pane", "-p", "-J", "-t", f"={name}:", "-S", "-40")
                    for kind, data in w.feed(name, c.stdout, rules):
                        if kind == "prompt":
                            key = rule_answer(rules, name, data, risky)
                            if key:
                                await asyncio.to_thread(tmux, "send-keys", "-t", f"={name}:", key)
                                audit("auto_answer", {"session": name, "key": key, "question": data["question"]}, "rule")
                                await ws.send(json.dumps({"type": "event", "event": "auto_answered", "session": name, "question": data["question"], "key": key}))
                                continue
                        await ws.send(json.dumps({"type": "event", "event": kind, "session": name, **data}))
        except Exception as e:
            print(f"watch error: {type(e).__name__}: {e}", flush=True)
        await asyncio.sleep(float(rules.get("poll_seconds", 2)))

async def run():
    cfg, tok = load_cfg(), token()
    backoff = 1
    while True:
        try:
            async with websockets.connect(cfg["relay"], max_size=2_000_000, ping_interval=20) as ws:
                await ws.send(json.dumps({"type": "hello", "token": tok}))
                w = json.loads(await ws.recv())
                if w.get("type") != "welcome":
                    raise SystemExit("Relay refused the token.")
                print(f"connected to {cfg['relay']}", flush=True); backoff = 1
                wt = asyncio.create_task(watch_loop(ws, cfg))
                try:
                  async for raw in ws:
                    d = json.loads(raw)
                    if d.get("type") == "rpc":
                        res = await asyncio.to_thread(handle, cfg, d.get("op"), d.get("args") or {}, bool(d.get("approved")))
                        await ws.send(json.dumps({"type": "result", "id": d["id"], "result": res}))
                finally:
                    wt.cancel()
        except SystemExit:
            raise
        except Exception as e:
            print(f"disconnected ({type(e).__name__}), retry in {backoff}s", flush=True)
            await asyncio.sleep(backoff); backoff = min(backoff * 2, 60)

if __name__ == "__main__":
    asyncio.run(run())
