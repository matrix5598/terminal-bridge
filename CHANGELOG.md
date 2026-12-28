# Changelog

> Deutsch weiter unten / German version below.

## 0.3.0 (2026-12-28)

Security release. Please update. Thanks to a community member who tried Terminal Bridge and reported the first two issues responsibly. That report started a full review of the code.

### Security
- **Fixed (critical): `press_key` could confirm risky prompts without approval.** The AI could answer a Claude Code permission prompt or a "Do you want to run rm -rf ...?" question with `1`, `y` or `Enter` through `press_key`, skipping the approval link that `answer_prompt` required. All input paths now share one central check (`policy.decide()`), and confirming keys on a risky prompt need approval.
- **Fixed (critical): `new_session.command` was not checked.** The first command of a new session ran without the risk check. It now goes through the same check as `send_text`; a blocked session is not started.
- **Fixed (critical): `send_text` could answer prompts.** Typing `1` or `y` into a waiting prompt with `send_text` had the same effect as the `press_key` issue.
- **Fixed (high): commands typed in pieces.** `send_text` with `enter: false` in several parts, followed by Enter, ran a command that no single part revealed. Enter now checks the whole command line in shells and the whole typed input in agents. History recall (Up, then Enter) is covered too.
- **Fixed (high): many bypasses of the risk check.** For example `rm -r -f ~`, `rm --recursive --force /`, `rm -rf ~/folder`, `r''m`, `\rm`, `/bin/rm`, `sudo`/`env`/`xargs` prefixes, `base64 -d | sh`, interpreter one-liners, `$(...)`, aliases, `PATH` tricks, `find -delete`, Unicode look-alikes and zero-width characters, PowerShell and cmd deletes, reading SSH keys or the keychain, and `--dangerously-skip-permissions`. The check now normalises text, parses command segments and fails closed in shells.
- **Fixed (high): control characters in `send_text`.** A carriage return or escape sequence inside the text could act as Enter or as other keys. Control characters are now rejected.
- **Fixed (high): approvals were not bound to the screen.** An approval for "answer 1" could be used after the prompt on screen had changed to a different one. Approvals are now bound to a hash of the screen content and refused if it changed.
- **Fixed (medium): long commands above the prompt box.** The prompt check only saw the last 14 lines. It now also checks the visible screen above the box. Local auto-answer rules use the same check.
- **Fixed (medium): Terminal Bridge's own sessions were reachable.** `tb-relay` and `tb-agent` could be read and typed into. They are now hidden and locked, and names starting with `tb-` are reserved.
- **Added (medium): optional approval PIN.** Even someone who has the approval link, or an AI that can send web requests, cannot approve without your PIN. Includes lockout against guessing.
- **Added (medium): approvals only on your phone.** `BRIDGE_APPROVAL_VIA=push` keeps approval links out of the chat when a public relay and push are configured.
- **Fixed (medium): approval page showed too little.** It now shows the reason and the relevant screen content, not just "answer 1".
- **Hardened (medium): network and logs.** No access log (request paths contain secrets), cross-origin browser requests to the MCP endpoint are rejected, security headers on all pages, rate limit for tool calls, cap on open approvals, cleanup of expired approvals, the agent refuses unencrypted `ws://` to remote hosts, a 1 second delay after a wrong agent token.
- **Hardened (low): session names and paths.** Names are limited to letters, digits, `_` and `-` (the old pattern allowed `.`, which tmux treats as a separator). `cwd` must exist and resolve inside `allowed_roots`. Text is sent with `send-keys -l --`, so text starting with `-` works.
- **Hardened (low): files on disk.** `config.json`, token files and the audit log are created with mode 600, the folder with 700. The audit log redacts common token formats.
- **Added: prompt injection notes.** Terminal output, pending prompts and events are marked as untrusted data in tool descriptions, server instructions and results.
- **Pinned dependencies** (`requirements.txt`, Dockerfile) and the `mcp-remote` version in the start scripts.

### Added
- Windows support: **WSL2 with tmux** (recommended, `start-local.sh`, registers Claude Desktop for Windows through `wsl.exe`) and a **native backend (beta)** without tmux using ConPTY (pywinpty) and pyte (`start-local.ps1`, `requirements-native.txt`).
- Linux support for the local mode (`start-local.sh`).
- `show_on_screen` opens Windows Terminal from WSL and common Linux terminals. `open_app` and `running_apps` work on Windows, WSL and Linux.
- Policy configuration: `mode` (`guard` or `allowlist`), `trusted_commands`, `approved_exact`, `extra_risky_patterns`, `protected_sessions`.
- `tbridge.py pin`, `tbridge.py doctor`, `tbridge.py version`.
- `SECURITY.md`, pytest suite with more than 270 tests including the reported bypasses, plus a security end-to-end test against real tmux.

### Compatibility
- Tool names and parameters are unchanged. Results gained fields (`untrusted`, `notice`, `running`, `running_kind`, `backend`, `risky`). Nothing was removed except that `list_sessions` no longer lists `tb-*` sessions.
- Behaviour is stricter: some actions that ran before now ask for approval, in particular confirming risky prompts with `press_key`, risky first commands in `new_session` and obfuscated shell commands.
- Session names with `.` are no longer accepted (tmux never kept them anyway).

## 0.2.0
- `start-local.command` (local mode on macOS), `open_app`, `running_apps`, `terminal_windows`, zsh quoting fix, ntfy topic always shown, QUICKSTART-macOS (EN/DE).

## 0.1.0
- Relay, agent, watcher, guard, push with one-tap answers.

---

# Änderungen (Deutsch)

## 0.3.0 (28.12.2026)

Sicherheits-Update. Bitte aktualisieren. Danke an ein Community-Mitglied, das Terminal Bridge ausprobiert und die ersten zwei Lücken verantwortungsvoll gemeldet hat. Daraus wurde eine komplette Prüfung des Codes.

### Sicherheit
- **Behoben (kritisch):** `press_key` konnte riskante Abfragen ohne Freigabe bestätigen. Jetzt laufen alle Eingabewege durch eine zentrale Prüfung.
- **Behoben (kritisch):** `new_session.command` wurde nicht geprüft. Jetzt dieselbe Prüfung wie bei `send_text`.
- **Behoben (kritisch):** `send_text` konnte Abfragen mit `1` oder `y` beantworten.
- **Behoben (hoch):** stückweise getippte Befehle und Befehle aus dem Verlauf. Enter prüft jetzt die ganze Zeile.
- **Behoben (hoch):** viele Umgehungen der Risiko-Prüfung (Schreibweisen von rm, Präfixe, base64, Einzeiler, Unicode-Tricks, PowerShell, Schlüssel lesen, Abschalten der Claude-Code-Rückfragen).
- **Behoben (hoch):** Steuerzeichen in `send_text` werden abgelehnt.
- **Behoben (hoch):** Freigaben sind an den Bildschirminhalt gebunden.
- **Behoben (mittel):** lange Befehle oberhalb der Abfrage werden mitgeprüft.
- **Behoben (mittel):** die eigenen Sitzungen der Bridge sind gesperrt.
- **Neu (mittel):** optionale Freigabe-PIN und Freigaben nur aufs Handy.
- **Gehärtet:** Netzwerk, Logs, Dateirechte, Sitzungsnamen, Pfade, feste Versionen der Abhängigkeiten.

### Neu
- Windows über **WSL2 mit tmux** (empfohlen) und **natives Backend (Beta)** ohne tmux.
- Linux im lokalen Modus.
- Konfigurierbare Allowlist und Denylist, `tbridge.py pin` und `doctor`, `SECURITY.md`, über 270 Tests.

### Kompatibilität
Tool-Namen und Parameter bleiben gleich. Manche Aktionen fragen jetzt nach einer Freigabe, die vorher ohne liefen.
