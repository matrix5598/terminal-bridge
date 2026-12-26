#!/usr/bin/env python3
"""tbridge: setup and run Terminal Bridge.

  python3 tbridge.py setup            create secrets (agent token in macOS Keychain or a chmod-600 file)
  python3 tbridge.py agent            run the agent on this computer
  python3 tbridge.py relay            run the relay (normally on Cloud Run / a VPS)
  python3 tbridge.py pause|resume     kill switch for the agent

Secrets are shown exactly once, on your own screen, never sent anywhere.
"""
import hashlib, json, os, secrets, subprocess, sys
from pathlib import Path

HOME = Path.home() / ".terminal-bridge"

def sha(s): return hashlib.sha256(s.encode()).hexdigest()

def store_token(tok: str) -> str:
    if sys.platform == "darwin":
        subprocess.run(["security", "delete-generic-password", "-s", "terminal-bridge"], capture_output=True)
        r = subprocess.run(["security", "add-generic-password", "-s", "terminal-bridge", "-a", os.environ.get("USER", "me"), "-w", tok], capture_output=True)
        if r.returncode == 0:
            return "macOS Keychain (service: terminal-bridge)"
    HOME.mkdir(parents=True, exist_ok=True)
    f = HOME / "token"
    f.write_text(tok)
    os.chmod(f, 0o600)
    return str(f) + " (chmod 600)"

def setup():
    HOME.mkdir(parents=True, exist_ok=True)
    relay = input("Relay URL (e.g. https://bridge-xyz.a.run.app) [http://127.0.0.1:8787]: ").strip() or "http://127.0.0.1:8787"
    roots = input("Folders the AI may work in, comma separated [~/dev]: ").strip() or "~/dev"
    agent_tok, conn_secret = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    where = store_token(agent_tok)
    ws = relay.replace("https://", "wss://").replace("http://", "ws://").rstrip("/") + "/agent"
    cfg = {"relay": ws, "allowed_roots": [r.strip() for r in roots.split(",") if r.strip()], "max_text": 8000}
    (HOME / "config.json").write_text(json.dumps(cfg, indent=2))
    print("\nAgent token stored in:", where)
    print("\n1) Relay environment (hashes only, safe to store in Secret Manager):")
    print(f"   BRIDGE_AGENT_TOKEN_SHA256={sha(agent_tok)}")
    print(f"   BRIDGE_CONNECTOR_SECRET_SHA256={sha(conn_secret)}")
    print(f"   BRIDGE_PUBLIC_URL={relay.rstrip('/')}")
    print("\n2) Add this URL as a custom connector in Claude (Settings > Connectors) or ChatGPT.")
    print("   Treat it like a password. It is shown only now:")
    print(f"   {relay.rstrip('/')}/mcp/{conn_secret}")
    print("\n3) Start the agent: python3 tbridge.py agent   (and run Claude Code inside tmux sessions)")

def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    here = Path(__file__).parent
    if cmd == "setup": setup()
    elif cmd == "agent": os.execv(sys.executable, [sys.executable, str(here / "agent.py")])
    elif cmd == "relay": os.execv(sys.executable, [sys.executable, str(here / "relay.py")])
    elif cmd == "pause": HOME.mkdir(parents=True, exist_ok=True); (HOME / "PAUSE").touch(); print("Paused.")
    elif cmd == "resume": (HOME / "PAUSE").unlink(missing_ok=True); print("Resumed.")
    else: print(__doc__)

if __name__ == "__main__":
    main()
