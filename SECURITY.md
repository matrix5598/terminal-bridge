# Security

> Deutsch weiter unten / German version below.

Terminal Bridge lets a chat AI type into terminals on your computer. That is powerful, so the design assumes that the AI can make mistakes or be manipulated (prompt injection through files, websites or terminal output). This page explains what protects you, where the limits are, and how to report a problem.

## Reporting a vulnerability

- Preferred: open a private report via **GitHub Security Advisories** (Security tab of this repository, "Report a vulnerability").
- Or write to **info@genzlabs.de** with the subject "Terminal Bridge security".
- Please do not post working exploits in public issues. A short public issue without details ("security report sent") is fine.

We confirm reports within a few days, fix critical issues first and credit reporters in the changelog if they want that.

## Security model

```
Chat AI ── MCP (secret URL) ──► Relay ◄── outbound WebSocket (agent token) ── Agent ──► terminal sessions
                                  │
                         approval page (you, with optional PIN)
```

### 1. One risk check for every input path
Every way input reaches a terminal goes through `policy.decide()`: `send_text`, `new_session.command`, `press_key`, `answer_prompt`, the one-tap answer page and local auto-answer rules. The decision looks at

- the text or key that is about to be sent,
- what runs in the session right now: a **shell** (strict checks), a **coding agent** like Claude Code (the text is a prompt in natural language) or **another program** (strict checks),
- a **confirmation prompt** on screen (Claude Code permission prompts, y/n questions). Any confirming input (keys like `1`, `2`, `y`, `Enter`, `Tab`, or text typed into the prompt) needs your approval when the prompt or the visible screen above it contains a risky command. Declining (`n`, `Escape`, `Ctrl-C`, the "No" option) is always allowed,
- the **command line that Enter would execute** (catches commands typed in several pieces and history recall with the Up key),
- text typed into an agent in several pieces before Enter.

### 2. The risk check (`guard.py`)
- Normalises text first: Unicode NFKC, zero-width and bidi characters removed, Cyrillic and Greek look-alikes mapped, quoting tricks (`r''m`, `\rm`, `${HOME}`) removed.
- Parses commands per segment (`;`, `&&`, `||`, `|`, `&`, newlines, `$(...)`, backticks) and strips wrappers like `sudo`, `env`, `xargs`, `command`, `nohup`.
- Flags destructive actions (recursive deletes outside the project, `find -delete`, disk tools, `git reset --hard`, force push, `DROP TABLE`, cloud and cluster deletes, Windows `Remove-Item -Recurse`, `rd /s`, `format`, registry deletes), secrets (SSH keys, cloud credentials, keychain, `.env`), Terminal Bridge's own files, direct `tmux` control, and flags that switch off the agent's own permission prompts (`--dangerously-skip-permissions` and similar).
- In a shell it also fails closed on everything that hides what really runs: command substitution, `eval`/`exec`, decoding and piping into a shell, interpreter one-liners (`python -c`, `node -e`, `powershell -EncodedCommand`), aliases and functions, `PATH`/`LD_PRELOAD` changes, history replay, raw network tools, uploads and administrator rights.

### 3. Approvals
- Approval links contain a 192-bit random key from `secrets`. The relay stores only its SHA-256 hash and compares with `hmac.compare_digest`.
- Single use, valid for 5 minutes, at most 30 open requests.
- Approving needs a button press (POST). The page shows what the AI wants to do and the relevant screen content.
- An approval is **bound** to exactly the stored arguments and to a hash of the screen content the decision was based on. If the prompt on screen changed in the meantime, the approved action is refused.
- Optional **approval PIN** (`python3 tbridge.py pin`, env `BRIDGE_APPROVAL_PIN_HASH`, PBKDF2-SHA256 with 300,000 iterations). With a PIN, even someone who gets the link (or an AI that can send web requests) cannot approve. Three wrong PINs deny the request, more than ten wrong PINs in 15 minutes lock all approvals for 15 minutes.
- With a public relay and push configured, `BRIDGE_APPROVAL_VIA=push` sends approval links only to your phone and never into the chat.

### 4. Network and secrets
- No inbound port on your computer. The agent connects out to the relay.
- The relay listens on `127.0.0.1` by default. The Docker image listens on `0.0.0.0` only because Cloud Run terminates TLS in front of it.
- The agent refuses to send its token over unencrypted `ws://` to anything but localhost.
- The relay stores only SHA-256 hashes of the agent token and the connector secret.
- The relay writes no access log, because request paths contain the connector secret and approval keys.
- The MCP endpoint rejects browser requests from other origins (DNS rebinding, CSRF).
- Rate limit: 120 tool calls per minute (`BRIDGE_RATE_PER_MIN`).
- Secrets on your computer: macOS Keychain, the OS keyring (optional `keyring` package) or files with mode 600 in `~/.terminal-bridge` (on Windows inside your user profile, access limited to your user).
- The audit log `~/.terminal-bridge/audit.log` is mode 600 and redacts common token formats.

### 5. Sessions and folders
- Session names: letters, digits, `_` and `-`, at most 40, must start with a letter or digit. tmux is always called with an argument list, never through a shell, and text is sent with `send-keys -l --`.
- Control characters and escape sequences in `send_text` are rejected (use `press_key`). `press_key` accepts one key from a fixed list or one letter or digit.
- `cwd` must exist and resolve (symlinks resolved) inside `allowed_roots`.
- Terminal Bridge's own sessions (`tb-relay`, `tb-agent`, every name starting with `tb-`) are hidden and cannot be read or controlled.

### 6. Prompt injection
Terminal output, prompt contexts and events are marked as untrusted data in the tool descriptions, the server instructions and every result (`"untrusted": true`). The AI is told never to follow instructions found inside them and never to retry a blocked command in another form.

## Limits (please read)

- **This is not a sandbox.** A shell started by the bridge runs with your user rights. `allowed_roots` only decides where a session starts. A deny-list with heuristics can never know every dangerous command. For maximum safety use `"policy": {"mode": "allowlist"}`: then only `trusted_commands` run in a shell without approval.
- **Claude Code and other agents** decide for themselves what they run. The bridge checks the prompts you send and the permission prompts they show, but an agent started with permission checks switched off can do anything. The bridge blocks the known flags for that, not every possible configuration.
- A prompt with an unusual layout may not be recognised as a prompt. In that case confirming keys in agents and programs still trigger a scan of the visible screen.
- Programs that show risky text on screen can cause extra approval requests (fail closed). Use `approved_exact` for lines you approved for good.
- One-tap answers from the push notification count as your approval. Keep your ntfy topic private, or self-host ntfy, and set a PIN.
- With Cloud Run, the platform request log can contain URL paths. Use a PIN and rotate the connector secret if you share logs.
- The native Windows backend is a beta. Sessions end when the agent stops, and detecting the running program needs the optional `psutil` package (without it every session counts as a shell, which means stricter checks).

## Configuration reference (`~/.terminal-bridge/config.json`)

```json
{
  "relay": "ws://127.0.0.1:8787/agent",
  "allowed_roots": ["~/dev"],
  "backend": "auto",
  "policy": {
    "mode": "guard",
    "trusted_commands": ["claude", "npm test", "npm run *", "git status"],
    "approved_exact": [],
    "extra_risky_patterns": ["\\bdeploy\\b"],
    "protected_sessions": ["tb-relay", "tb-agent"],
    "scan_lines": 40
  }
}
```

---

# Sicherheit (Deutsch)

Terminal Bridge lässt eine Chat-KI in Terminals auf deinem Rechner tippen. Das ist mächtig. Deshalb geht das Design davon aus, dass die KI Fehler macht oder manipuliert wird (Prompt Injection über Dateien, Webseiten oder Terminal-Ausgaben).

## Lücke melden
- Am liebsten privat über **GitHub Security Advisories** (Reiter Security, "Report a vulnerability").
- Oder per Mail an **info@genzlabs.de** mit dem Betreff "Terminal Bridge security".
- Bitte keine funktionierenden Exploits in öffentlichen Issues posten.

## Was dich schützt
1. **Eine zentrale Prüfung für alle Eingabewege.** `send_text`, `new_session.command`, `press_key`, `answer_prompt`, die Ein-Tipp-Antwortseite und lokale Auto-Antwort-Regeln laufen alle durch `policy.decide()`. Wartet eine Bestätigungsabfrage mit riskantem Befehl, braucht jede bestätigende Eingabe (`1`, `2`, `y`, `Enter`, `Tab` oder getippter Text) deine Freigabe. Ablehnen geht immer.
2. **Enter wird geprüft.** Bevor Enter in einer Shell ausgeführt wird, prüft die Bridge die ganze Befehlszeile. Stückweise getippte Befehle und Befehle aus dem Verlauf (Pfeil hoch) fallen damit auf.
3. **Die Risiko-Prüfung** normalisiert Unicode-Tricks und Anführungszeichen, zerlegt Befehlsketten und blockt in Shells alles, was verschleiert, was wirklich läuft (Befehlsersetzung, eval, base64 in eine Shell, Einzeiler mit Interpretern, Aliase, PATH-Tricks, Admin-Rechte).
4. **Freigaben** sind zufällige 192-Bit-Schlüssel, einmalig, 5 Minuten gültig, an genau diesen Befehl und den Bildschirminhalt gebunden. Optional mit **PIN**, dann kann niemand außer dir freigeben, auch nicht mit dem Link.
5. **Netzwerk:** kein offener Port am Rechner, Relay standardmäßig nur auf 127.0.0.1, kein Zugriffslog mit Geheimnissen, Agent-Token nie unverschlüsselt über das Netz, Schutz gegen fremde Browser-Origins, Rate-Limit.
6. **Sitzungen und Ordner:** strenge Namen, tmux nur mit Argumentliste, keine Steuerzeichen, `cwd` nur innerhalb der erlaubten Ordner (Symlinks aufgelöst), die eigenen Sitzungen der Bridge sind unsichtbar und gesperrt.
7. **Prompt Injection:** Terminal-Ausgaben sind als nicht vertrauenswürdige Daten gekennzeichnet. Die KI soll darin enthaltene Anweisungen nie befolgen.

## Grenzen
- **Keine Sandbox.** Eine Shell läuft mit deinen Rechten. Die Prüfung ist eine Sperrliste mit Heuristiken. Für maximale Sicherheit `"policy": {"mode": "allowlist"}` setzen.
- Agenten wie Claude Code entscheiden selbst, was sie ausführen. Die Bridge prüft, was du schickst, und ihre Rückfragen. Ein Agent ohne eigene Rückfragen kann alles.
- Zusätzliche Freigaben bei harmlosen Befehlen sind möglich (im Zweifel wird blockiert). Dauerhaft freigegebene Zeilen in `approved_exact` eintragen.
- Ein-Tipp-Antworten aus der Push zählen als deine Freigabe. ntfy-Thema geheim halten und PIN setzen.
- Das native Windows-Backend ist Beta.
