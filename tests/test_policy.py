"""Central decision used by every input path."""
import pytest
from policy import DEFAULT_POLICY, decide, classify, load_policy, is_protected, check_command
from watcher import detect_prompt
from test_watcher import CC_BASH, CC_RISKY, YN

P = load_policy({})
RISKY = detect_prompt(CC_RISKY)
SAFE = detect_prompt(CC_BASH)
RISKY_YN = detect_prompt("About to run: rm -rf ~/projects\nContinue? (y/n)")


@pytest.mark.parametrize("key", ["1", "2", "y", "Y", "Enter", "Tab", "a"])
def test_confirm_keys_on_risky_prompt_need_approval(key):
    d = decide(P, kind="agent", key=key, prompt=RISKY)
    assert d and "risky" in d["reason"] and d["bind"] == RISKY["hash"]


@pytest.mark.parametrize("key", ["3", "n", "N", "Escape", "C-c", "Up", "Down", "BSpace"])
def test_declining_or_moving_is_allowed(key):
    assert decide(P, kind="agent", key=key, prompt=RISKY) is None


def test_yes_no_prompt_with_risky_context():
    assert RISKY_YN and decide(P, kind="program", key="y", prompt=RISKY_YN)
    assert decide(P, kind="program", key="n", prompt=RISKY_YN) is None


def test_safe_prompt_can_be_answered():
    assert decide(P, kind="agent", key="1", prompt=SAFE) is None


@pytest.mark.parametrize("text", ["1", "y", "yes", "2\n"])
def test_send_text_cannot_answer_risky_prompt(text):
    assert decide(P, kind="program", text=text, enter=True, prompt=RISKY)


def test_split_typing_in_shell_is_caught_on_enter():
    # "rm -r" was typed earlier with enter=false, now "f ~" plus Enter
    d = decide(P, kind="shell", text="f ~", enter=True, cursor_text="user@mac app % rm -r")
    assert d is None or d  # text alone is harmless; the line decides
    d = decide(P, kind="shell", text="", enter=True, cursor_text="$ rm -rf ~")
    assert d and "command line" in d["reason"]


def test_history_recall_then_enter():
    assert decide(P, kind="shell", key="Enter", cursor_text="$ git reset --hard HEAD~5")


@pytest.mark.parametrize("prompt", ["$ ", "user@mac app % ", "➜  app git:(main) ✗ ", "PS C:\\Users\\me> ", "root@box:~# ", "❯ "])
def test_enter_on_clean_shell_line(prompt):
    assert decide(P, kind="shell", key="Enter", cursor_text=prompt + "npm test") is None
    assert decide(P, kind="shell", key="Enter", cursor_text=prompt + "rm -rf ~")


def test_split_typing_into_agent_buffer():
    d = decide(P, kind="agent", text="rf ~/Documents", enter=True, buffer="please run rm -")
    assert d and "typed input" in d["reason"]


def test_prose_to_agent_is_not_shell_checked():
    assert decide(P, kind="agent", text="Use $(pwd) in the docs and explain eval", enter=True) is None


def test_same_text_to_shell_is_strict():
    assert decide(P, kind="shell", text="echo $(pwd)", enter=True)


def test_unknown_program_confirm_key_scans_screen():
    tail = "terraform will destroy 12 resources\nterraform destroy\nEnter a value:"
    assert decide(P, kind="program", key="Enter", tail=tail)
    assert decide(P, kind="program", text="yes", enter=True, tail=tail)


def test_classify():
    assert classify(P, "zsh") == "shell" and classify(P, "-bash") == "shell" and classify(P, "pwsh.exe") == "shell"
    assert classify(P, "claude") == "agent" and classify(P, "node") == "agent"
    assert classify(P, "python3") == "program" and classify(P, "") == "program"


def test_protected_sessions():
    assert is_protected(P, "tb-agent") and is_protected(P, "tb-relay") and is_protected(P, "tb-anything")
    assert not is_protected(P, "shop")


def test_allowlist_mode():
    p = load_policy({"policy": {"mode": "allowlist"}})
    assert check_command(p, "npm test") is None
    assert check_command(p, "git status") is None
    assert check_command(p, "make deploy")
    assert check_command(p, "npm test; whoami")
    assert check_command(p, "claude --dangerously-skip-permissions")   # trusted pattern never overrides the guard


def test_approved_exact_and_extra_patterns():
    p = load_policy({"policy": {"approved_exact": ["rm -rf ~/tmp/cache"], "extra_risky_patterns": [r"\bdeploy\b"]}})
    assert check_command(p, "rm -rf ~/tmp/cache") is None
    assert check_command(p, "rm -rf ~/tmp/cache2")
    assert check_command(p, "npm run deploy")


def test_bad_extra_pattern_fails_closed():
    p = load_policy({"policy": {"extra_risky_patterns": ["("]}})
    assert check_command(p, "ls")


def test_unknown_mode_falls_back_to_guard():
    assert load_policy({"policy": {"mode": "yolo"}})["mode"] == "guard"


def test_long_command_above_the_prompt_box():
    long_cmd = "cat <<'X' > run.sh\nrm -rf ~/projects\n" + "\n".join(f"echo step {i}" for i in range(20)) + "\nX"
    screen = long_cmd + "\n" + CC_BASH
    p = detect_prompt(screen)
    assert p and "rm -rf" not in p["context"]                     # outside the prompt box window
    tail = "\n".join(screen.splitlines()[-40:])
    assert decide(P, kind="agent", key="1", prompt=p, tail=tail)


def test_unrecognised_prompt_enter_scans_screen():
    assert decide(P, kind="agent", key="Enter", tail="Bash(rm -rf ~/x)\n  Allow this? press enter\n")
