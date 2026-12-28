import os, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class FakeBackend:
    """In-memory terminal for unit tests: records what would be sent."""
    name = "fake"

    def __init__(self):
        self.screens, self.fg, self.cursor, self.sent = {}, {}, {}, []

    def add(self, name, screen="$ ", fg="zsh", cursor=None):
        self.screens[name], self.fg[name] = screen, fg
        self.cursor[name] = cursor if cursor is not None else screen.splitlines()[-1] if screen else ""

    def names(self): return list(self.screens)
    def list_sessions(self): return [{"name": n, "windows": 1, "attached": False, "idle_seconds": 0, "cwd": "/", "running": self.fg[n]} for n in self.screens]
    def exists(self, n): return n in self.screens
    def new(self, n, cwd, width=200, height=50):
        self.add(n); self.sent.append(("new", n, cwd)); return True, ""
    def send_literal(self, n, t):
        self.sent.append(("text", n, t)); self.cursor[n] = self.cursor.get(n, "") + t
    def send_key(self, n, k):
        self.sent.append(("key", n, k))
        if k == "Enter": self.cursor[n] = "$ "
    def capture(self, n, lines=60): return self.screens[n]
    def foreground(self, n): return self.fg[n]
    def cursor_text(self, n, k=3): return self.cursor.get(n, "")
    def attach_hint(self, n): return []


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".terminal-bridge").mkdir(parents=True)
    dev = tmp_path / "dev" / "app"
    dev.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return tmp_path


@pytest.fixture
def agent_env(fake_home, monkeypatch):
    import agent
    monkeypatch.setattr(agent, "HOME", fake_home / "home" / ".terminal-bridge")
    monkeypatch.setattr(agent, "AUDIT", fake_home / "home" / ".terminal-bridge" / "audit.log")
    be = FakeBackend()
    cfg = {"allowed_roots": [(fake_home / "dev").resolve()], "max_text": 8000, "relay": "ws://127.0.0.1:1/agent"}
    agent.init(cfg, be)
    agent.BUF.clear()
    return agent, be, cfg
