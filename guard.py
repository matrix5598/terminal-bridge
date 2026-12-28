#!/usr/bin/env python3
"""safe-guard: the risk check behind Terminal Bridge, also usable as a Claude Code PreToolUse hook.

analyze(text, mode) returns a short reason when the text looks risky, otherwise None.

Modes
  core    destructive commands, secrets, bridge self-protection, dangerous agent flags.
          Used for prose (prompts typed into Claude Code) and for the Claude Code hook.
  shell   core plus obfuscation heuristics (command substitution, eval, decode and pipe
          into a shell, interpreter one-liners, aliases, PATH tricks). Fail closed: anything
          that hides what really runs needs approval. Used when the text goes into a shell.
  prompt  same as shell. Used for the context of a waiting confirmation prompt.

This is a deny-list with heuristics, not a sandbox. See SECURITY.md for the limits.
Stdlib only. Free by Genzlabs (https://genzlabs.de). MIT.
"""
import json, re, shlex, sys, unicodedata

# ---------- normalisation (homoglyphs, zero-width chars, quotes, escapes) ----------
_CONFUSABLES = {
    # Cyrillic
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "к": "k", "м": "m", "т": "t",
    "н": "h", "в": "b", "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "ɡ": "g", "г": "r", "ԛ": "q", "ԝ": "w",
    "А": "A", "Е": "E", "О": "O", "Р": "P", "С": "C", "Х": "X", "К": "K", "М": "M", "Т": "T", "Н": "H", "В": "B",
    # Greek
    "ο": "o", "α": "a", "ρ": "p", "ε": "e", "ν": "v", "τ": "t", "ι": "i", "κ": "k", "χ": "x", "υ": "u",
    # punctuation look-alikes
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "―": "-", "−": "-", "﹣": "-",
    "“": '"', "”": '"', "„": '"', "‟": '"', "‘": "'", "’": "'", "‚": "'", "‛": "'", "`": "`",
    "⁄": "/", "∕": "/", "⧸": "/", "～": "~", "〜": "~", "˜": "~", "\u00a0": " ", "\u3000": " ",
    "；": ";", "｜": "|", "＆": "&", "＄": "$",
}
_TRANS = str.maketrans(_CONFUSABLES)


def normalize(text: str) -> str:
    """NFKC, drop format characters (zero-width, bidi), map look-alikes, unify newlines."""
    t = unicodedata.normalize("NFKC", str(text))
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Cf")
    t = t.translate(_TRANS)
    return t.replace("\r\n", "\n").replace("\r", "\n")


def dequote(text: str) -> str:
    """Remove shell quoting tricks: r''m, r\"\"m, \\rm, r\\m, ${HOME}."""
    t = re.sub(r"\\(?=[A-Za-z0-9/._~-])", "", text)
    t = t.replace("''", "").replace('""', "")
    t = t.replace("'", "").replace('"', "")
    t = re.sub(r"\$\{(\w+)\}", r"$\1", t)
    return t


# ---------- regex rules, applied to the whole normalised text in every mode ----------
CORE_RULES = [
    (r"\bdrop\s+(database|schema|table)\b", "DROP statement"),
    (r"\btruncate\s+table\s+\w+|\btruncate\s+\w+\s*;", "TRUNCATE statement"),
    (r"\bdelete\s+from\s+[\w.\"`\[\]]+\s*(;|$|\"|')", "DELETE without WHERE"),
    (r"\bflushall\b|\bflushdb\b|\bdropdatabase\s*\(", "wiping a database"),
    (r"--dangerously-skip-permissions|--allow-dangerously-skip-permissions|bypasspermissions|"
     r"--dangerously-bypass-approvals-and-sandbox|(^|\s)--yolo\b", "disabling the agent's own permission prompts"),
    (r"\btmux\b[^\n]{0,60}\b(send-keys|send|run-shell|run|kill-server|kill-session|set-buffer|setb|paste-buffer|pasteb|"
     r"load-buffer|loadb|pipe-pane|pipep|source-file|source|respawn-pane|respawnp|respawn-window)\b", "controlling tmux directly"),
    (r"\.terminal-bridge\b|\btbridge(\.py)?\s+(resume|setup|pin)\b", "touching Terminal Bridge's own files or settings"),
    (r"(^|[\s/\"'])(\.ssh/|id_rsa|id_ed25519|id_ecdsa|id_dsa)\b|\.aws/credentials|\.git-credentials|\.config/gh/hosts|"
     r"\.docker/config\.json|\.kube/config|\.gnupg\b|login\.keychain|keychains/", "reading or moving private keys or credentials"),
    (r"\bsecurity\s+(find-generic-password|find-internet-password|dump-keychain|export|delete-generic-password|delete-internet-password)\b",
     "reading the system keychain"),
    (r"\b(curl|wget|iwr|invoke-webrequest|irm|invoke-restmethod)\b[^|;&\n]*\|\s*(sudo\s+)?((ba|z|da|k|fi)?sh|python[0-9.]*|perl|ruby|node|php|pwsh|powershell|iex|invoke-expression|osascript)\b",
     "piping a download into a shell"),
    (r"\b(ba|z)?sh\s+<\s*\(\s*(curl|wget)|\bsource\s+<\s*\(\s*(curl|wget)", "running a downloaded script"),
    (r":\s*\(\s*\)\s*\{[^}]*:\s*\|\s*:", "fork bomb"),
    (r"\bxargs\b[^\n|;]*\b(rm|shred|unlink|rmdir)\b", "deleting a list of files with xargs"),
    (r"\bgit\s+push\b[^;&|\n]*(\s--force\b|\s-f\b|\s--force-with-lease\b|\s--mirror\b|\s--delete\b|\s-d\b|\s\+\S+|\s:\S+)", "force push or deleting a remote branch"),
    (r"\bterraform\s+(destroy|apply\b[^\n]*-auto-approve)|\bpulumi\s+destroy\b", "destroying infrastructure"),
    (r"\bgcloud\b[^\n]*\bdelete\b|\bfirebase\s+(firestore:delete|projects:delete|hosting:disable|database:remove|functions:delete)\b",
     "deleting cloud resources"),
    (r"\bkubectl\s+delete\s+(namespace|ns|all|pv|pvc|node)\b|\bkubectl\s+delete\b[^\n]*--all\b|\bhelm\s+(uninstall|delete)\b", "deleting cluster resources"),
    (r"\baws\s+s3\s+(rm\b[^\n]*--recursive|rb\b)|\baws\b[^\n]*\bdelete-(bucket|db-instance|stack|table)\b", "deleting cloud resources"),
    (r"\bdocker\s+(system|volume|image|container)\s+prune\b|\bdocker\s+volume\s+rm\b", "deleting docker data"),
    (r"\b(prisma\s+migrate\s+reset|supabase\s+db\s+reset|dropdb|heroku\s+apps:destroy|gh\s+repo\s+delete|gh\s+release\s+delete)\b", "irreversible reset or delete"),
    (r"\b(npm|pnpm|yarn)\s+(publish|unpublish)\b|\bcargo\s+publish\b|\btwine\s+upload\b", "publishing a package"),
    (r"(>>?|\btee\s+(-a\s+)?)\s*\S*(authorized_keys|\.bashrc|\.zshrc|\.zshenv|\.zprofile|\.bash_profile|\.profile|launchagents|launchdaemons)\b",
     "changing shell startup files or SSH access"),
    (r"(>>?|\btee\s+(-a\s+)?)\s*/etc/|(>>?)\s*/dev/(sd|disk|nvme|hd)", "writing to system files or disks"),
    # Windows
    (r"\bremove-item\b[^\n]*-recurse|\b(del|erase)\s+[^\n]*/s\b|\b(rd|rmdir)\s+[^\n]*/s\b", "recursive delete (Windows)"),
    (r"\bformat(-volume)?\s+[a-z]:|\bformat-volume\b|\bclear-disk\b|\bremove-partition\b|\bdiskpart\b|\bbcdedit\b|"
     r"\bvssadmin\s+delete\b|\bwmic\s+shadowcopy\s+delete\b|\bcipher\s+/w\b|\bwevtutil\s+cl\b", "disk or system change (Windows)"),
    (r"\breg(\.exe)?\s+delete\b|\bremove-itemproperty\b[^\n]*hk(lm|cu)", "deleting registry keys"),
    (r"\bset-executionpolicy\s+(unrestricted|bypass)\b|-verb\s+runas\b|\btakeown\b|\bicacls\b[^\n]*/grant\b", "weakening Windows security"),
    (r"\b(stop|restart)-computer\b", "shutting down the computer"),
]

# extra heuristics for text that goes into a shell (fail closed)
SHELL_RULES = [
    (r"\$\(|`|<\(|>\(", "command substitution hides what really runs"),
    (r"(^|[;&|\s(])(eval|exec)\s", "eval/exec hides what really runs"),
    (r"\|\s*(sudo\s+)?((ba|z|da|k|fi|c|tc)?sh|python[0-9.]*|perl|ruby|node|deno|bun|php|pwsh|powershell|iex|invoke-expression|osascript|xargs\s+(-\S+\s+)*(ba|z)?sh)\b",
     "piping into a shell or interpreter"),
    (r"\b(ba|z|da|k|fi)?sh\s+(-\w+\s+)*-c\b|\bpython[0-9.]*\s+(-\w+\s+)*-c\b|\b(node|deno|bun)\s+(-\w+\s+)*(-e|--eval|-p|--print)\b|"
     r"\bperl\s+(-\w+\s+)*-e\b|\bruby\s+(-\w+\s+)*-e\b|\bphp\s+-r\b|\bosascript\s+(-\w+\s+)*-e\b|\bawk\b[^\n]*\bsystem\s*\(",
     "interpreter one-liner"),
    (r"\b(pwsh|powershell)(\.exe)?\b[^\n]*\s-(c|command|e|ec|enc|encodedcommand)\b|\binvoke-expression\b|(^|[;|\s])iex\b|frombase64string",
     "PowerShell inline or encoded command"),
    (r"\bbase64\s+(-\w+\s+)*(-d|--decode|-D)\b|\bxxd\s+(-\w+\s+)*-r\b|\bopenssl\s+(enc|base64)\b[^\n]*\s-d\b|\\x[0-9a-f]{2}|\$'|\\[0-7]{3}|\\u[0-9a-f]{4}",
     "decoding or escaping hidden text"),
    (r"\$\{?ifs\}?|\$\{!", "shell variable tricks"),
    (r"\balias\s+[\w.-]+=|\bunalias\b|\bfunction\s+[\w.-]+|(^|[;&|\s])[\w.-]+\s*\(\)\s*\{", "redefining commands"),
    (r"(^|[;&|\s])(export\s+)?(path|ld_preload|ld_library_path|dyld_insert_libraries|dyld_library_path|prompt_command|bash_env|env|zdotdir)=",
     "changing PATH or loader variables"),
    (r"\b(ba|z|da)?sh\s*<<|\bpython[0-9.]*\s*<<|(^|\s)!!|(^|\s)![-0-9]|\bfc\s+-s\b", "here-doc into a shell or history replay"),
    (r"\b(nc|ncat|netcat|socat|telnet)\b", "raw network connection"),
    (r"(^|[;&|(\s])(sudo|doas|su|run0|pkexec|gsudo)(\s|$)", "running as administrator"),
    (r"\bcurl\b[^\n]*(\s-T\b|--upload-file|\s-d\s*@|--data(-binary|-raw|-urlencode)?\s*@|\s-F\s*\S*=@)|\bwget\b[^\n]*--post-file",
     "uploading a file"),
    (r"(^|\s)\.env(\.[\w-]+)?\b|\.pem\b|\.p12\b|\.pfx\b|\.keystore\b|serviceaccount[\w-]*\.json|credentials\.json", "touching a secrets file"),
    (r"\bprintenv\b|(^|[;&|]\s*)(env|set)\s*($|[;&|])|\bget-childitem\s+env:|\bgci\s+env:|\bdir\s+env:", "printing environment secrets"),
    (r"\bcrontab\b|\blaunchctl\s+(load|bootstrap|submit)\b|\bschtasks\b|\bregister-scheduledtask\b", "scheduling a persistent job"),
]

WRAPPERS = {"sudo", "doas", "env", "command", "builtin", "exec", "nohup", "nice", "time", "timeout", "stdbuf", "xargs",
            "caffeinate", "ionice", "chronic", "unbuffer", "noglob", "busybox", "run0", "pkexec"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish", "tcsh", "csh", "pwsh", "powershell", "cmd", "nu"}
_ANYWHERE = {"rm", "unlink", "rmdir", "remove-item", "ri", "del", "erase", "rd", "trash", "find", "shred", "wipe", "srm",
             "wipefs", "fdisk", "sfdisk", "parted", "gdisk", "diskutil", "dd", "chmod", "chown", "chgrp", "git",
             "shutdown", "reboot", "halt", "poweroff", "killall", "pkill", "launchctl", "systemctl", "rsync"}
_SEP = re.compile(r"\n|;|&&|\|\||\||&|\$\(|`|\(|\)|\{|\}")


def _segments(text: str):
    for seg in _SEP.split(text):
        seg = seg.strip()
        if not seg:
            continue
        try:
            toks = shlex.split(seg, posix=True)
        except ValueError:
            toks = seg.split()
        # leading env assignments and wrappers (sudo -u x, timeout 5, env -i ...)
        i = 0
        while i < len(toks):
            t = toks[i]
            if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", t):
                i += 1; continue
            base = t.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
            if base.endswith(".exe"):
                base = base[:-4]
            if base in WRAPPERS:
                i += 1
                while i < len(toks) and (toks[i].startswith("-") or re.fullmatch(r"\d+[smhd]?", toks[i])):
                    i += 1
                continue
            break
        toks = toks[i:]
        # every position can start a command: catches "please run rm -rf ~" in prose and "echo x rm ..." chains
        for j in range(len(toks)):
            cmd = toks[j].rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
            if cmd.endswith(".exe"):
                cmd = cmd[:-4]
            if j and cmd not in _ANYWHERE and not cmd.startswith("mkfs"):
                continue
            yield cmd, toks[j + 1:], toks[j], j == 0


def _wide(target: str) -> bool:
    """True when a delete target reaches outside the current project folder."""
    t = target.strip()
    if t in ("", ".", "./", "*", "./*", ".*", "..", "../", "../*", ".git", "./.git", ".git/"):
        return True
    if t.startswith(("/", "~", "$", "\\")) or re.match(r"^[a-zA-Z]:", t):
        return True
    parts = re.split(r"[\\/]+", t)
    return ".." in parts or parts[0] in ("*", ".*")


def _segment_rules(text: str, shell: bool):
    for cmd, args, raw0, first in _segments(text):
        flags = [a for a in args if a.startswith("-") and a != "--"]
        if "--" in args:
            targets = [a for a in args[:args.index("--")] if not a.startswith("-")] + args[args.index("--") + 1:]
        else:
            targets = [a for a in args if not a.startswith("-")]
        low = [a.lower() for a in args]
        if shell and first and re.match(r"^\$[\w{(]", raw0):
            return "variable used as a command"
        if cmd in ("rm", "unlink", "rmdir", "remove-item", "ri", "del", "erase", "rd", "trash"):
            recursive = any(f in ("-r", "-R", "--recursive", "-recurse") or re.fullmatch(r"-[a-zA-Z]*[rR][a-zA-Z]*", f) for f in flags)
            if "--no-preserve-root" in low:
                return "rm --no-preserve-root"
            if recursive and any(_wide(t) for t in targets):
                return "recursive delete outside the project"
            if recursive and not targets:
                return "recursive delete without a clear target"
            if any(t in ("*", "/*", "~/*", ".*") for t in targets):
                return "deleting everything in a folder"
        if cmd == "find" and ("-delete" in low or any(a in ("-exec", "-execdir", "-ok", "-okdir") for a in low) and
                              any(x in ("rm", "shred", "unlink", "mv") for x in low)):
            return "find with delete"
        if cmd in ("shred", "wipe", "srm", "wipefs", "fdisk", "sfdisk", "parted", "gdisk") or cmd.startswith("mkfs"):
            return "wiping or partitioning disks"
        if cmd == "diskutil" and any(a.startswith(("erase", "zero", "secureerase", "partition", "reformat", "apfs")) for a in low):
            return "erasing a disk"
        if cmd == "dd" and any(a.startswith("of=") for a in low):
            return "dd writing to a device or file"
        if cmd in ("chmod", "chown", "chgrp") and (any(f in ("-R", "--recursive") or re.fullmatch(r"-[a-zA-Z]*R[a-zA-Z]*", f) for f in flags)
                                                   and (any(_wide(t) for t in targets[1:]) or "777" in args)):
            return f"{cmd} -R on a wide path"
        if cmd == "chmod" and any(a in ("777", "a+rwx", "o+w") for a in args) and any(_wide(t) for t in targets[1:]):
            return "chmod 777 on a wide path"
        if cmd == "git" and args:
            sub = low[0]
            if sub == "reset" and "--hard" in low:
                return "git reset --hard"
            if sub == "clean" and any(re.fullmatch(r"-[a-z]*f[a-z]*", a) or a == "--force" for a in low[1:]):
                return "git clean -f"
            if sub == "branch" and ("-D" in args or "--delete" in low and "--force" in low) and any(t in ("main", "master") for t in targets[1:]):
                return "deleting main branch"
            if sub in ("checkout", "restore") and ("." in args[1:] or ":/" in args[1:]) :
                return "discarding all local changes"
            if sub == "stash" and len(low) > 1 and low[1] in ("clear", "drop"):
                return "deleting stashed work"
            if sub in ("filter-branch", "filter-repo") or (sub == "reflog" and "expire" in low) or (sub == "update-ref" and "-d" in low):
                return "rewriting git history"
        if cmd in ("shutdown", "reboot", "halt", "poweroff", "init") and (cmd != "init" or args[:1] in (["0"], ["6"])):
            return "shutting down the computer"
        if cmd == "kill" and ("-1" in args[-1:] or any(a == "-1" for a in targets)):
            return "killing all processes"
        if cmd in ("killall", "pkill") and any(a in ("-9", "-kill", "-sigkill") for a in low):
            return "force-killing processes"
        if cmd == "launchctl" and any(a in ("unload", "remove", "bootout", "disable") for a in low):
            return "changing system services"
        if cmd == "systemctl" and any(a in ("stop", "disable", "mask", "kill") for a in low):
            return "changing system services"
        if shell and cmd in ("osascript", "security"):
            return f"{cmd} can control the computer or read secrets"
        if shell and cmd in SHELLS and any(a.lower() in ("-c", "-command", "/c", "/k", "-encodedcommand", "-enc", "-e", "-ec") for a in args):
            return "nested shell with inline command"
        if shell and cmd in ("source", ".") and targets and re.match(r"^(https?:|/dev/|<)", targets[0]):
            return "sourcing a remote or hidden script"
        if shell and cmd in ("scp", "sftp", "rsync") and any(":" in t and not re.match(r"^[a-zA-Z]:\\", t) for t in targets):
            return "copying files to another machine"
        if cmd == "rsync" and "--delete" in low:
            return "rsync --delete"
    return None


def analyze(text: str, mode: str = "core"):
    """Return a short reason if the text is risky, else None. mode: core | shell | prompt."""
    if not text:
        return None
    n = normalize(text)
    shell = mode in ("shell", "prompt")
    variants = [n.lower()]
    dq = dequote(n).lower()
    if dq != variants[0]:
        variants.append(dq)
    for v in variants:
        for pat, why in CORE_RULES:
            if re.search(pat, v, re.IGNORECASE | re.MULTILINE):
                return why
        if shell:
            for pat, why in SHELL_RULES:
                if re.search(pat, v, re.IGNORECASE | re.MULTILINE):
                    return why
    for v in (n, dequote(n)):
        why = _segment_rules(v, shell)
        if why:
            return why
    if mode == "core":
        # Claude Code "!" bash mode: a prose line that starts with ! runs in a shell
        for line in n.splitlines():
            if line.lstrip().startswith("!") and len(line.strip()) > 1:
                why = analyze(line.lstrip()[1:], "shell")
                if why:
                    return why
    return None


def check(cmd: str):
    """Backwards compatible entry point (core rules)."""
    return analyze(cmd, "core")


def main():
    """Claude Code PreToolUse hook: ask before risky Bash commands."""
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    if data.get("tool_name") != "Bash":
        return 0
    why = check(str((data.get("tool_input") or {}).get("command", "")))
    if why:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
              "permissionDecisionReason": f"safe-guard: {why} detected. Check it and make sure a backup exists."}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
