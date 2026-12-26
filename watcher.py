"""Terminal Bridge watcher: notices when a session is stuck waiting for you.

Detects
  - Claude Code style permission prompts ("Do you want to ...?" + "1. Yes / 2. ... / 3. No")
  - generic yes/no prompts ("(y/n)", "[Y/n]", "Continue?")
  - sessions that went quiet after working (idle = probably done, waiting for the next prompt)

Then either answers by a local rule (only safe, explicitly allowed prompts) or reports
an event so the relay can push it to your phone with one-tap answer buttons.

Free core by Genzlabs (https://genzlabs.de). MIT.
"""
import fnmatch, hashlib, json, re, time
from pathlib import Path

OPT_RE = re.compile(r"^[\s│|]*(?:[❯>›▶*]\s*)?(\d)[.)]\s+(.{1,90}?)\s*[│|]?\s*$")
Q_RE = re.compile(r"(do you want to[^?]{0,120}\?|would you like to[^?]{0,120}\?|allow [^?]{0,120}\?|proceed\?|continue\?)", re.I)
YN_RE = re.compile(r"(\(y/n\)|\[y/n\]|\[Y/n\]|\[y/N\]|\(yes/no\))\s*:?\s*$", re.I)
BOX = "│|╭╮╰╯─"

def _clean(line: str) -> str:
    return line.strip().strip(BOX).strip()

def detect_prompt(screen: str):
    """Return {'kind','question','options','context','hash'} or None. Looks at the last 25 lines."""
    lines = [l.rstrip() for l in screen.splitlines()]
    while lines and not lines[-1].strip():
        lines.pop()
    lines = lines[-25:]
    if not lines:
        return None
    tail = lines[-14:]
    opts, qline, last_opt = [], None, -1
    for i, l in enumerate(tail):
        m = OPT_RE.match(l)
        if m:
            opts.append((m.group(1), _clean(m.group(2)))); last_opt = i
    # the question must still be the last thing on screen (allow a box border or a short hint below it)
    if opts and len(tail) - 1 - last_opt > 2:
        opts = []
    for l in reversed(tail):
        m = Q_RE.search(_clean(l))
        if m:
            qline = _clean(l); break
    kind = None
    if qline and len(opts) >= 2 and [o[0] for o in opts][:2] == ["1", "2"]:
        kind = "choice"
    elif YN_RE.search(lines[-1].strip()):
        kind = "yesno"; qline = _clean(lines[-1]); opts = [("y", "Yes"), ("n", "No")]
    if not kind:
        return None
    ctx = "\n".join(_clean(l) for l in tail if _clean(l))[-900:]
    h = hashlib.sha256((kind + qline + "|".join(k + v for k, v in opts) + ctx).encode()).hexdigest()[:16]
    return {"kind": kind, "question": qline[:160], "options": opts[:5], "context": ctx, "hash": h}

def load_rules(home: Path) -> dict:
    r = {"auto_answer": [], "notify_idle": True, "idle_seconds": 45, "min_active_seconds": 20, "poll_seconds": 2}
    f = home / "rules.json"
    if f.exists():
        try:
            r.update(json.loads(f.read_text()))
        except Exception:
            pass
    return r

def rule_answer(rules: dict, session: str, prompt: dict, risky_fn):
    """A local rule may answer only if the whole prompt passes the safety guard."""
    if risky_fn(prompt["context"]):
        return None
    for rule in rules.get("auto_answer", []):
        if not fnmatch.fnmatch(session, rule.get("session", "*")):
            continue
        if rule.get("match", "").lower() in (prompt["question"] + "\n" + prompt["context"]).lower():
            key = str(rule.get("key", ""))
            if key in [k for k, _ in prompt["options"]]:
                return key
    return None

class Watch:
    """Per-session state machine fed with screen snapshots."""
    def __init__(self):
        self.s = {}

    def feed(self, session: str, screen: str, rules: dict, now: float = None):
        now = now or time.time()
        st = self.s.setdefault(session, {"hash": None, "changed": now, "active_from": None, "prompt": None, "idle_sent": True})
        h = hashlib.sha256(screen.encode()).hexdigest()
        events = []
        if h != st["hash"]:
            if st["active_from"] is None:
                st["active_from"] = now
            st["hash"], st["changed"], st["idle_sent"] = h, now, False
        p = detect_prompt(screen)
        if p and p["hash"] != st["prompt"]:
            st["prompt"] = p["hash"]
            events.append(("prompt", p))
        elif not p:
            st["prompt"] = None
        quiet = now - st["changed"]
        worked = st["active_from"] is not None and (st["changed"] - st["active_from"]) >= rules["min_active_seconds"]
        if rules.get("notify_idle") and not p and not st["idle_sent"] and quiet >= rules["idle_seconds"] and worked:
            st["idle_sent"] = True; st["active_from"] = None
            last = [l for l in screen.splitlines() if l.strip()][-3:]
            events.append(("idle", {"last_lines": "\n".join(_clean(l) for l in last)[-300:]}))
        if quiet >= rules["idle_seconds"] and not worked:
            st["active_from"] = None
        return events
