"""Platform detection and the OS specific operations (no real apps are started)."""
import subprocess
import pytest
import backends


def test_platform_kind_detects_wsl(monkeypatch, tmp_path):
    monkeypatch.setattr(backends.sys, "platform", "linux")
    monkeypatch.delenv("WSL_DISTRO_NAME", raising=False)
    f = tmp_path / "version"
    f.write_text("Linux version 5.15.167.4-microsoft-standard-WSL2")
    real = backends.Path
    monkeypatch.setattr(backends, "Path", lambda p: f if p == "/proc/version" else real(p))
    assert backends.platform_kind() == "wsl"
    f.write_text("Linux version 6.1 generic")
    assert backends.platform_kind() == "linux"
    monkeypatch.setattr(backends.sys, "platform", "win32")
    assert backends.platform_kind() == "windows"
    monkeypatch.setattr(backends.sys, "platform", "darwin")
    assert backends.platform_kind() == "macos"


@pytest.fixture
def no_exec(monkeypatch):
    calls = []

    def fake_run(argv, **kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(subprocess, "Popen", lambda argv, **kw: calls.append(argv))
    return calls


def test_open_app_windows_arguments(agent_env, fake_home, monkeypatch, no_exec):
    agent, be, cfg = agent_env
    monkeypatch.setattr(agent, "platform_kind", lambda: "windows")
    assert not agent.handle(cfg, "open_app", {"app": "calc & del /s C:\\"}, False)["ok"]
    assert not agent.handle(cfg, "open_app", {"app": "notepad", "path": "C:\\Windows\\win.ini"}, False)["ok"]
    bad = fake_home / "dev" / "app" / "a&b"; bad.mkdir()
    r = agent.handle(cfg, "open_app", {"app": "code", "path": str(bad)}, False)
    assert not r["ok"] and "safely" in r["error"]
    assert agent.handle(cfg, "open_app", {"app": "code", "path": str(fake_home / "dev" / "app")}, False)["ok"]
    assert no_exec[-1][:5] == ["cmd", "/c", "start", "", "code"]


def test_open_app_macos_and_linux(agent_env, fake_home, monkeypatch, no_exec):
    agent, be, cfg = agent_env
    monkeypatch.setattr(agent, "platform_kind", lambda: "macos")
    assert agent.handle(cfg, "open_app", {"app": "Xcode"}, False)["ok"] and no_exec[-1] == ["open", "-a", "Xcode"]
    assert not agent.handle(cfg, "open_app", {"app": "Xcode", "path": "/etc"}, False)["ok"]
    monkeypatch.setattr(agent, "platform_kind", lambda: "linux")
    assert not agent.handle(cfg, "open_app", {"app": "Xcode"}, False)["ok"]


def test_terminal_windows_off_macos(agent_env, monkeypatch):
    agent, be, cfg = agent_env
    monkeypatch.setattr(agent, "platform_kind", lambda: "windows")
    r = agent.handle(cfg, "terminal_windows", {}, False)
    assert r["ok"] and r["windows"] == []


def test_show_on_screen_wsl_uses_argument_list(agent_env, monkeypatch, no_exec):
    agent, be, cfg = agent_env
    be.add("shop")
    be.name = "tmux"
    monkeypatch.setattr(agent, "platform_kind", lambda: "wsl")
    monkeypatch.setattr(agent.shutil, "which", lambda x: "/mnt/c/Windows/System32/cmd.exe" if x == "cmd.exe" else None)
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    assert agent.handle(cfg, "show_on_screen", {"session": "shop"}, False)["ok"]
    assert no_exec[-1] == ["cmd.exe", "/c", "start", "", "wt.exe", "wsl.exe", "-d", "Ubuntu", "-e", "tmux", "attach", "-t", "shop"]
