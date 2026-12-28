"""Terminal Bridge policy: ONE risk decision for every way input reaches a terminal.

send_text, new_session.command, press_key, answer_prompt, one-tap answers and local
auto-answer rules all call decide(). It looks at
  - the text or key that is about to be sent,
  - what runs in the session right now (shell, coding agent like Claude Code, other program),
  - a confirmation prompt on screen (Claude Code permission prompt, y/n question),
  - what is already typed on the command line (split typing, history recall),
and returns None (allowed) or {"reason", "bind"}. "bind" is a hash of the screen content the
decision was based on, so an approval only works for exactly that screen.

Fail closed: when in doubt, the user has to approve.
Free core by Genzlabs (https://genzlabs.de). MIT.
"""
import fnmatch, hashlib, re
from guard import analyze

SHELL_NAMES = ["sh", "bash", "zsh", "dash", "ksh", "fish", "tcsh", "csh", "pwsh", "powershell", "cmd", "nu", "login"]
AGENT_NAMES = ["claude", "codex", "aider", "gemini", "node", "opencode", "cursor-agent", "goose", "amp", "qwen"]

DEFAULT_POLICY = {
    # guard: deny-list plus fail-closed heuristics (default)
    # allowlist: in a shell, only trusted_commands run without approval
    "mode": "guard",
    "trusted_commands": ["claude", "claude --model *", "claude --continue", "claude -c", "claude --resume*", "codex", "git status", "git status *",
                         "git diff", "git diff *", "git log", "git log *", "git branch", "ls", "ls *", "pwd", "npm test", "npm test *",
                         "npm run *", "pnpm test", "pnpm run *", "yarn test", "pytest", "pytest *", "flutter test", "flutter test *",
                         "flutter analyze", "make test", "cargo test", "go test ./..."],
    # exact lines that you approved for good (skip the check). Exact match only, no patterns.
    "approved_exact": [],
    # your own extra rules (regular expressions). A match always needs approval.
    "extra_risky_patterns": [],
    "agent_commands": AGENT_NAMES,
    "shell_commands": SHELL_NAMES,
    # bridge-internal sessions the AI must never touch
    "protected_sessions": ["tb-relay", "tb-agent"],
    "protected_prefixes": ["tb-"],
    "scan_lines": 40,
}

SAFE_KEYS = {"Escape", "C-c", "Up", "Down", "Left", "Right", "BSpace", "n", "N"}
COMMIT_KEYS = {"Enter"}
_META = re.compile(r"[;&|`$<>\n\\(){}]")


def load_policy(cfg: dict) -> dict:
    p = dict(DEFAULT_POLICY)
    user = cfg.get("policy") or {}
    for k, v in user.items():
        if k in p:
            p[k] = v
    if p["mode"] not in ("guard", "allowlist"):
        p["mode"] = "guard"
    return p


def h(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode("utf-8", "replace")).hexdigest()[:16]


def classify(policy: dict, foreground: str) -> str:
    """shell | agent | program. Unknown programs are treated strictly."""
    f = (foreground or "").strip().lower().lstrip("-")
    f = f.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if f.endswith(".exe"):
        f = f[:-4]
    if f in policy["shell_commands"]:
        return "shell"
    if f in policy["agent_commands"]:
        return "agent"
    return "program"


def is_protected(policy: dict, session: str) -> bool:
    return session in policy["protected_sessions"] or any(session.startswith(p) for p in policy["protected_prefixes"])


def _extra(policy: dict, text: str):
    for pat in policy["extra_risky_patterns"]:
        try:
            if re.search(pat, text, re.IGNORECASE | re.MULTILINE):
                return f"matches your rule {pat!r}"
        except re.error:
            return "invalid extra_risky_patterns entry (fail closed)"
    return None


def check_command(policy: dict, text: str):
    """Text that a shell (or unknown program) will execute."""
    if not text.strip():
        return None
    if text.strip() in policy["approved_exact"] and not _extra(policy, text):
        return None
    why = analyze(text, "shell") or _extra(policy, text)
    if why:
        return why
    if policy["mode"] == "allowlist":
        for line in [l.strip() for l in text.splitlines() if l.strip()]:
            if _META.search(line) or not any(fnmatch.fnmatchcase(line, pat) for pat in policy["trusted_commands"]):
                return f"'{line[:60]}' is not on the allowlist (allowlist mode)"
    return None


def check_prose(policy: dict, text: str):
    """Text typed into a coding agent like Claude Code (a prompt in natural language)."""
    if not text.strip() or text.strip() in policy["approved_exact"]:
        return _extra(policy, text) if text.strip() else None
    return analyze(text, "core") or _extra(policy, text)


def check_prompt_context(policy: dict, context: str):
    return analyze(context, "prompt") or _extra(policy, context)


def option_is_no(prompt: dict, key: str) -> bool:
    for k, label in prompt.get("options", []):
        if k == key:
            return label.strip().lower().startswith(("no", "nein", "cancel", "abort", "deny", "reject"))
    return False


def decide(policy: dict, *, kind: str, text: str = None, key: str = None, enter: bool = False,
           prompt: dict = None, cursor_text: str = "", tail: str = "", buffer: str = ""):
    """Central decision. kind = classify(...) of the session's foreground process.

    text/enter: send_text (enter=True means Enter follows)
    key: press_key / answer_prompt
    prompt: detect_prompt() result for the current screen, or None
    cursor_text: shell command line already typed (lines up to the cursor)
    tail: last lines of the screen
    buffer: text typed by the bridge since the last Enter (agent and program sessions)
    """
    # 1) a confirmation prompt is waiting: any confirming input answers it
    if prompt:
        confirming = (key is not None and key not in SAFE_KEYS and not option_is_no(prompt, key)) or \
                     (text is not None and text.strip()[:1] not in ("", "n", "N"))
        if confirming:
            # long commands can start above the prompt box: look at the visible tail as well
            why = check_prompt_context(policy, prompt.get("context", "") + "\n" + (tail or ""))
            if why:
                return {"reason": f"the prompt on screen contains a risky command ({why})", "bind": prompt["hash"]}
    # 2) the text itself
    if text:
        why = check_prose(policy, text) if kind == "agent" else check_command(policy, text)
        if why:
            return {"reason": why, "bind": h("text", text)}
    commit = enter or key in COMMIT_KEYS
    # 3) Enter executes whatever is on the command line (split typing, history recall with Up)
    if kind == "shell" and commit and not prompt:
        line = (cursor_text or "") + (text or "")
        why = check_command(policy, line) if line.strip() else None
        if why:
            return {"reason": f"the command line would run something risky ({why})", "bind": h("line", line)}
        return None
    if kind in ("agent", "program") and commit and buffer and not prompt:
        joined = buffer + (text or "")
        why = check_prose(policy, joined) if kind == "agent" else check_command(policy, joined)
        if why:
            return {"reason": f"the typed input would send something risky ({why})", "bind": h("buf", joined)}
    # 4) a confirming key in a full-screen program: look at what it is confirming
    if not prompt and key is not None and key not in SAFE_KEYS and kind != "shell":
        region = tail
        why = check_prompt_context(policy, region) if kind == "program" else check_prose(policy, region)
        if why:
            return {"reason": f"the screen shows a risky command that this key may confirm ({why})", "bind": h("tail", region)}
    if not prompt and kind == "program" and text is not None and len(text.strip()) <= 4 and commit:
        why = check_prompt_context(policy, tail)
        if why:
            return {"reason": f"the screen shows a risky command that this answer may confirm ({why})", "bind": h("tail", tail)}
    return None
