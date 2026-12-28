"""Prompt and idle detection. Run with pytest or directly: python3 tests/test_watcher.py"""
import os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from watcher import detect_prompt, rule_answer, Watch, load_rules
from guard import check

CC_BASH = """
╭──────────────────────────────────────────────────────────╮
│ Bash command                                             │
│                                                          │
│   npm test                                               │
│   Run the test suite                                     │
│                                                          │
│ Do you want to proceed?                                  │
│ ❯ 1. Yes                                                 │
│   2. Yes, and don't ask again for npm test commands      │
│   3. No, and tell Claude what to do differently (esc)    │
╰──────────────────────────────────────────────────────────╯
"""
CC_EDIT = """ Edit file
 src/pricing.py
 Do you want to make this edit to pricing.py?
 ❯ 1. Yes
   2. Yes, allow all edits during this session (shift+tab)
   3. No, and tell Claude what to do differently (esc)
"""
CC_RISKY = CC_BASH.replace("npm test   ", "rm -rf ~   ")
YN = "Overwrite existing config? [y/N] "
NONE = "$ ls\nREADME.md  src\n$ "


def test_bash_prompt():
    p = detect_prompt(CC_BASH)
    assert p and p["kind"] == "choice" and p["options"][0] == ("1", "Yes") and "proceed" in p["question"].lower()


def test_edit_prompt():
    p2 = detect_prompt(CC_EDIT)
    assert p2 and len(p2["options"]) == 3 and "edit" in p2["question"]


def test_yes_no_prompt():
    assert (detect_prompt(YN) or {}).get("kind") == "yesno"


def test_no_prompt_on_plain_shell():
    assert detect_prompt(NONE) is None


def test_rules():
    p, p2 = detect_prompt(CC_BASH), detect_prompt(CC_EDIT)
    rules = {"auto_answer": [{"session": "*", "match": "make this edit", "key": "1"}]}
    assert rule_answer(rules, "shop", p2, check) == "1"
    assert rule_answer(rules, "shop", p, check) is None
    rp = detect_prompt(CC_RISKY)
    rules2 = {"auto_answer": [{"session": "*", "match": "proceed", "key": "1"}]}
    assert rp is not None and rule_answer(rules2, "shop", rp, check) is None


def test_idle_and_prompt_once():
    w = Watch(); R = load_rules(Path("/nonexistent")); R["idle_seconds"] = 10; R["min_active_seconds"] = 5
    ev = []
    for i, txt in enumerate(["a", "ab", "abc", "abcd"]):
        ev += w.feed("s", txt, R, now=100 + i * 3)
    ev += w.feed("s", "abcd", R, now=125)
    assert [e[0] for e in ev] == ["idle"]
    assert w.feed("s", "abcd", R, now=140) == []
    w2 = Watch(); e1 = w2.feed("x", CC_BASH, R, now=1); e2 = w2.feed("x", CC_BASH, R, now=3)
    assert [e[0] for e in e1] == ["prompt"] and e2 == []


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    bad = 0
    for f in fns:
        try:
            f(); print("PASS", f.__name__)
        except AssertionError:
            bad += 1; print("FAIL", f.__name__)
    print(f"{len(fns) - bad} passed, {bad} failed"); sys.exit(1 if bad else 0)
