#!/usr/bin/env python3
"""tbridge: setup and run Terminal Bridge.

  python3 tbridge.py setup            create secrets (agent token in macOS Keychain / OS keyring / a private file)
  python3 tbridge.py agent            run the agent on this computer
  python3 tbridge.py relay            run the relay (normally on Cloud Run / a VPS, or locally)
  python3 tbridge.py pin              create a hash for an approval PIN (BRIDGE_APPROVAL_PIN_HASH)
  python3 tbridge.py doctor           check platform, backend and configuration
  python3 tbridge.py pause|resume     kill switch for the agent
  python3 tbridge.py version

Secrets are shown exactly once, on your own screen, never sent anywhere.
Works on macOS, Linux, Windows with WSL2 (recommended) and native Windows (beta).
"""
import getpass, hashlib, json, os, secrets, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from version import __version__

HOME = Path.home() / ".terminal-bridge"


def sha(s): return hashlib.sha256(s.encode()).hexdigest()


def private_write(path: Path, text: str):
    """Write a file only the current user can read (0600 on macOS/Linux; user profile ACL on Windows)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(path.parent, 0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    if os.name != "nt":
        os.chmod(path, 0o600)


def make_pin_hash(pin: str, iterations: int = 300_000) -> str:
    salt = secrets.token_bytes(16)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${hashlib.pbkdf2_hmac('sha256', pin.encode(), salt, iterations).hex()}"


def store_token(tok: str) -> str:
    if sys.platform == "darwin":
        subprocess.run(["security", "delete-generic-password", "-s", "terminal-bridge"], capture_output=True)
        r = subprocess.run(["security", "add-generic-password", "-s", "terminal-bridge", "-a", os.environ.get("USER", "me"), "-w", tok], capture_output=True)
        if r.returncode == 0:
            return "macOS Keychain (service: terminal-bridge)"
    try:
        import keyring  # optional: Windows Credential Manager, Linux Secret Service
        keyring.set_password("terminal-bridge", "agent", tok)
        return "OS keyring (service: terminal-bridge)"
    except Exception:
        pass
    f = HOME / "token"
    private_write(f, tok)
    return str(f) + (" (private to your Windows user)" if os.name == "nt" else " (chmod 600)")


def ask_pin() -> str:
    while True:
        pin = getpass.getpass("Approval PIN (4 to 12 digits, Enter to skip): ").strip()
        if not pin:
            return ""
        if pin.isdigit() and 4 <= len(pin) <= 12 and getpass.getpass("Repeat PIN: ").strip() == pin:
            return pin
        print("PINs did not match or are not 4 to 12 digits. Try again.")


def setup():
    HOME.mkdir(parents=True, exist_ok=True)
    relay = input("Relay URL (e.g. https://bridge-xyz.a.run.app) [http://127.0.0.1:8787]: ").strip() or "http://127.0.0.1:8787"
    roots = input("Folders the AI may start sessions in, comma separated [~/dev]: ").strip() or "~/dev"
    agent_tok, conn_secret = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    where = store_token(agent_tok)
    ws = relay.replace("https://", "wss://").replace("http://", "ws://").rstrip("/") + "/agent"
    cfg = {"relay": ws, "allowed_roots": [r.strip() for r in roots.split(",") if r.strip()], "max_text": 8000,
           "backend": "auto", "policy": {"mode": "guard"}}
    private_write(HOME / "config.json", json.dumps(cfg, indent=2))
    print("\nAn approval PIN protects the approval page: even if someone (or the AI) gets the link, only you can approve.")
    pin = ask_pin()
    print("\nAgent token stored in:", where)
    print("\n1) Relay environment (hashes only, safe to store in Secret Manager):")
    print(f"   BRIDGE_AGENT_TOKEN_SHA256={sha(agent_tok)}")
    print(f"   BRIDGE_CONNECTOR_SECRET_SHA256={sha(conn_secret)}")
    print(f"   BRIDGE_PUBLIC_URL={relay.rstrip('/')}")
    if pin:
        print(f"   BRIDGE_APPROVAL_PIN_HASH={make_pin_hash(pin)}")
    print("\n2) Add this URL as a custom connector in Claude (Settings > Connectors) or ChatGPT.")
    print("   Treat it like a password. It is shown only now:")
    print(f"   {relay.rstrip('/')}/mcp/{conn_secret}")
    print("\n3) Start the agent: python3 tbridge.py agent")


def doctor():
    from backends import platform_kind, TmuxBackend, NativeBackend
    kind = platform_kind()
    print(f"Terminal Bridge {__version__}")
    print(f"Platform: {kind} (Python {sys.version.split()[0]})")
    print(f"tmux: {'found' if TmuxBackend.available() else 'missing'}")
    print(f"native backend (beta): {'available' if NativeBackend.available() else 'not installed (pip install -r requirements-native.txt)'}")
    if kind == "windows" and not TmuxBackend.available():
        print("Tip: the recommended way on Windows is WSL2: wsl --install, then inside Ubuntu: sudo apt install tmux python3-venv")
    cfg = HOME / "config.json"
    if cfg.exists():
        c = json.loads(cfg.read_text(encoding="utf-8-sig"))
        print(f"Config: {cfg}")
        print(f"  relay: {c.get('relay')}")
        print(f"  allowed_roots: {c.get('allowed_roots')}")
        print(f"  backend: {c.get('backend', 'auto')}, policy mode: {(c.get('policy') or {}).get('mode', 'guard')}")
        if os.name != "nt" and cfg.stat().st_mode & 0o077:
            print(f"  WARNING: {cfg} is readable by others. Run: chmod 600 {cfg}")
    else:
        print("Config: missing. Run: python3 tbridge.py setup (or the start-local script)")
    print(f"Paused: {'yes' if (HOME / 'PAUSE').exists() else 'no'}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    here = Path(__file__).parent
    if cmd == "setup": setup()
    elif cmd == "agent": sys.exit(subprocess.call([sys.executable, str(here / "agent.py")]))
    elif cmd == "relay": sys.exit(subprocess.call([sys.executable, str(here / "relay.py")]))
    elif cmd == "pin":
        pin = ask_pin()
        if pin:
            print(f"BRIDGE_APPROVAL_PIN_HASH={make_pin_hash(pin)}")
    elif cmd == "doctor": doctor()
    elif cmd == "pause": HOME.mkdir(parents=True, exist_ok=True); (HOME / "PAUSE").touch(); print("Paused.")
    elif cmd == "resume": (HOME / "PAUSE").unlink(missing_ok=True); print("Resumed.")
    elif cmd in ("version", "--version"): print(__version__)
    else: print(__doc__)


if __name__ == "__main__":
    main()
