"""Terminal backends for Terminal Bridge.

tmux    macOS, Linux and Windows through WSL2 (recommended everywhere).
native  BETA. No tmux needed: the agent starts shells itself in a pseudo terminal
        (ConPTY via pywinpty on Windows, ptyprocess elsewhere) and renders the screen
        with pyte. Sessions live only as long as the agent runs.

Every call to an external program uses an argument list, never a shell.
Free core by Genzlabs (https://genzlabs.de). MIT.
"""
import os, re, shutil, subprocess, sys, threading, time
from pathlib import Path

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")


def platform_kind() -> str:
    """macos | wsl | linux | windows"""
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("win"):
        return "windows"
    try:
        if "microsoft" in Path("/proc/version").read_text().lower() or os.environ.get("WSL_DISTRO_NAME"):
            return "wsl"
    except OSError:
        pass
    return "linux"


def valid_name(name: str) -> bool:
    return isinstance(name, str) and NAME_RE.match(name) is not None


class TmuxBackend:
    name = "tmux"

    def __init__(self, tmux_bin: str = None):
        self.bin = tmux_bin or shutil.which("tmux") or "tmux"

    @staticmethod
    def available() -> bool:
        return shutil.which("tmux") is not None

    def run(self, *a: str) -> subprocess.CompletedProcess:
        return subprocess.run([self.bin, *a], capture_output=True, text=True, timeout=10)

    @staticmethod
    def _t(session: str) -> str:
        return f"={session}:"

    def names(self) -> list:
        r = self.run("list-sessions", "-F", "#{session_name}")
        return [n for n in r.stdout.splitlines() if n] if r.returncode == 0 else []

    def list_sessions(self) -> list:
        r = self.run("list-sessions", "-F", "#{session_name}|#{session_windows}|#{session_attached}|#{session_activity}|#{pane_current_path}|#{pane_current_command}")
        if r.returncode != 0:
            return []
        out = []
        for line in r.stdout.strip().splitlines():
            n, w, att, act, path, cmd = (line.split("|", 5) + [""] * 6)[:6]
            out.append({"name": n, "windows": int(w or 0), "attached": att not in ("", "0"),
                        "idle_seconds": max(0, int(time.time()) - int(act or 0)), "cwd": path, "running": cmd})
        return out

    def exists(self, session: str) -> bool:
        return valid_name(session) and self.run("has-session", "-t", f"={session}").returncode == 0

    def new(self, session: str, cwd: str, width: int = 200, height: int = 50):
        r = self.run("new-session", "-d", "-s", session, "-c", cwd, "-x", str(width), "-y", str(height))
        return r.returncode == 0, r.stderr.strip()

    def send_literal(self, session: str, text: str):
        if text:
            self.run("send-keys", "-t", self._t(session), "-l", "--", text)

    def send_key(self, session: str, key: str):
        self.run("send-keys", "-t", self._t(session), key)

    def capture(self, session: str, lines: int = 60) -> str:
        return self.run("capture-pane", "-p", "-J", "-t", self._t(session), "-S", f"-{int(lines)}").stdout

    def foreground(self, session: str) -> str:
        return self.run("display-message", "-p", "-t", self._t(session), "#{pane_current_command}").stdout.strip()

    def cursor_text(self, session: str, n: int = 12) -> str:
        """The command line being typed: the logical (unwrapped) line that holds the cursor."""
        r = self.run("display-message", "-p", "-t", self._t(session), "#{cursor_y}")
        try:
            y = int(r.stdout.strip())
        except ValueError:
            return ""
        c = self.run("capture-pane", "-p", "-J", "-t", self._t(session), "-S", str(max(0, y - n + 1)), "-E", str(y))
        lines = c.stdout.rstrip("\n").split("\n")
        return lines[-1] if lines else ""

    def attach_hint(self, session: str) -> list:
        return ["tmux", "attach", "-t", session]


# ---------- native backend (BETA) ----------
NATIVE_KEYS = {"Enter": "\r", "Escape": "\x1b", "C-c": "\x03", "Up": "\x1b[A", "Down": "\x1b[B", "Right": "\x1b[C",
               "Left": "\x1b[D", "Tab": "\t", "BSpace": "\x7f", "S-Enter": "\x1b\r"}


class _NativeSession:
    def __init__(self, proc, screen, stream, cwd, shell):
        self.proc, self.screen, self.stream, self.cwd, self.shell = proc, screen, stream, cwd, shell
        self.lock = threading.Lock()
        self.activity = time.time()
        self.thread = None


class NativeBackend:
    """Pseudo-terminal backend without tmux (BETA)."""
    name = "native"

    def __init__(self, shell: list = None, pty_factory=None):
        self.sessions = {}
        self.shell = shell or self.default_shell()
        self._factory = pty_factory

    @staticmethod
    def default_shell() -> list:
        if sys.platform.startswith("win"):
            for c in ("pwsh.exe", "powershell.exe", "cmd.exe"):
                p = shutil.which(c)
                if p:
                    return [p, "-NoLogo"] if "powershell" in c or "pwsh" in c else [p]
            return ["cmd.exe"]
        return [os.environ.get("SHELL") or "/bin/sh"]

    @staticmethod
    def available() -> bool:
        try:
            import pyte  # noqa: F401
            if sys.platform.startswith("win"):
                import winpty  # noqa: F401
            else:
                import ptyprocess  # noqa: F401
            return True
        except ImportError:
            return False

    def _spawn(self, argv, cwd, cols, rows):
        if self._factory:
            return self._factory(argv, cwd, cols, rows)
        if sys.platform.startswith("win"):
            from winpty import PtyProcess
            return PtyProcess.spawn(argv, cwd=cwd, dimensions=(rows, cols))
        from ptyprocess import PtyProcessUnicode
        return PtyProcessUnicode.spawn(argv, cwd=cwd, dimensions=(rows, cols), env=dict(os.environ, TERM="xterm-256color"))

    def _reader(self, s: _NativeSession):
        while True:
            try:
                data = s.proc.read(4096)
            except (EOFError, OSError):
                break
            except Exception:
                break
            if not data:
                if not s.proc.isalive():
                    break
                time.sleep(0.02); continue
            if isinstance(data, bytes):
                data = data.decode("utf-8", "replace")
            with s.lock:
                s.stream.feed(data)
                s.activity = time.time()

    def _alive(self, session: str) -> bool:
        s = self.sessions.get(session)
        if s and not s.proc.isalive():
            self.sessions.pop(session, None)
            return False
        return s is not None

    def names(self) -> list:
        return [n for n in list(self.sessions) if self._alive(n)]

    def list_sessions(self) -> list:
        return [{"name": n, "windows": 1, "attached": False, "idle_seconds": int(time.time() - self.sessions[n].activity),
                 "cwd": self.sessions[n].cwd, "running": self.foreground(n)} for n in self.names()]

    def exists(self, session: str) -> bool:
        return valid_name(session) and self._alive(session)

    def new(self, session: str, cwd: str, width: int = 200, height: int = 50):
        import pyte
        if self.exists(session):
            return False, "exists"
        try:
            proc = self._spawn(self.shell, cwd, width, height)
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"
        screen = pyte.HistoryScreen(width, height, history=2000, ratio=0.5)
        if not sys.platform.startswith("win"):
            # answer terminal queries (cursor position etc.); ConPTY does this itself on Windows
            screen.write_process_input = lambda data: proc.write(data)
        s = _NativeSession(proc, screen, pyte.Stream(screen), cwd, Path(self.shell[0]).name)
        s.thread = threading.Thread(target=self._reader, args=(s,), daemon=True)
        s.thread.start()
        self.sessions[session] = s
        return True, ""

    def send_literal(self, session: str, text: str):
        s = self.sessions[session]
        if text:
            s.proc.write(text)

    def send_key(self, session: str, key: str):
        s = self.sessions[session]
        s.proc.write(NATIVE_KEYS.get(key, key))

    @staticmethod
    def _line(row, cols) -> str:
        return "".join(row[x].data for x in range(cols)).rstrip()

    def capture(self, session: str, lines: int = 60) -> str:
        s = self.sessions[session]
        with s.lock:
            cols = s.screen.columns
            hist = [self._line(r, cols) for r in list(s.screen.history.top)]
            disp = [l.rstrip() for l in s.screen.display]
        return "\n".join((hist + disp)[-int(lines):] if lines else hist + disp)

    def foreground(self, session: str) -> str:
        s = self.sessions.get(session)
        if not s:
            return ""
        try:
            import psutil
            kids = psutil.Process(s.proc.pid).children(recursive=True)
            if kids:
                return max(kids, key=lambda p: p.create_time()).name()
        except Exception:
            pass
        return s.shell

    def cursor_text(self, session: str, n: int = 1) -> str:
        s = self.sessions[session]
        with s.lock:
            y = s.screen.cursor.y
            disp = s.screen.display
            return "\n".join(l.rstrip() for l in disp[max(0, y - n + 1): y + 1])

    def attach_hint(self, session: str) -> list:
        return []

    def close_all(self):
        for s in self.sessions.values():
            try:
                s.proc.terminate(force=True)
            except Exception:
                pass
        self.sessions.clear()


def make_backend(cfg: dict):
    want = (cfg.get("backend") or "auto").lower()
    if want == "tmux" or (want == "auto" and TmuxBackend.available()):
        return TmuxBackend()
    if want in ("native", "auto") and NativeBackend.available():
        return NativeBackend(shell=cfg.get("native_shell"))
    hint = {"windows": "Install WSL2 and run the agent inside it (wsl --install, then sudo apt install tmux), "
                       "or pip install pywinpty pyte psutil for the native beta backend.",
            "macos": "brew install tmux", "linux": "sudo apt install tmux (or your package manager)",
            "wsl": "sudo apt install tmux"}[platform_kind()]
    raise SystemExit(f"No terminal backend available. {hint}")
