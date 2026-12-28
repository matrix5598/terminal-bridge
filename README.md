<div align="center">

# Terminal Bridge

**Your Claude Code never waits on you again.**

Claude Code stops at *"Do you want to proceed? 1. Yes / 2. No"* and you are not at your desk. Hours lost. Terminal Bridge notices it, sends a push to your phone with the answer buttons, and your session keeps going after one tap. Or your chat AI (Claude, ChatGPT) answers for you by your rules, and can start sessions, paste prompts and read the output.

[![License: MIT](https://img.shields.io/badge/license-MIT-black)](LICENSE)
[![By Genzlabs](https://img.shields.io/badge/by-genzlabs.de-ff6b00)](https://genzlabs.de/en/)
[![Version](https://img.shields.io/badge/version-0.3.0-blue)](CHANGELOG.md)
![Platforms](https://img.shields.io/badge/macOS%20%C2%B7%20Linux%20%C2%B7%20Windows%20(WSL2)-supported-2ea043)

</div>

---

> **0.3.0 is a security update. Please update.** A community member reported that `press_key` could confirm risky prompts and that the first command of `new_session` was not checked. Both are fixed, together with everything a full review found: one central risk check for every input path, approvals bound to the screen, optional approval PIN, much stronger command checks, hardened relay. New: Windows support (WSL2 recommended, native beta) and Linux. Details: [CHANGELOG.md](CHANGELOG.md) and [SECURITY.md](SECURITY.md). Tool names and parameters did not change.
>
> **0.3.0 ist ein Sicherheits-Update. Bitte aktualisieren.** Alle gemeldeten Lücken sind behoben, dazu alles aus einer kompletten Prüfung. Neu: Windows (WSL2 empfohlen, nativ als Beta) und Linux. Details auf Deutsch weiter unten und in [SECURITY.md](SECURITY.md).

## Why

You are away from your laptop. In the Claude app you plan the next step, but the work has to happen in a terminal on your computer: paste this prompt into Claude Code, press 1 to approve, check the tests. Copying blocks of text between devices is the bottleneck.

Terminal Bridge turns your computer into a tool your chat AI can use:

```
You (phone, Claude/ChatGPT app)
   │  "Open a session in ~/dev/shop, start claude and paste this prompt"
   ▼
Chat AI ── MCP connector ──► Relay (your Cloud Run / VPS) ◄── outbound WebSocket ── Agent (your computer) ──► tmux / native terminal
```

## The problem it fixes

You start a long task, leave, and come back to this:

```
│ Do you want to proceed?
│ ❯ 1. Yes
│   2. Yes, and don't ask again
│   3. No
```

It has been waiting for three hours. Terminal Bridge watches your tmux sessions and:

1. **Push to your phone** the moment a session waits: *"shop: waiting for you"* with the question *"Do you want to proceed?"*
2. **One tap answers it.** The link opens a page with the question, the command and the options as big buttons. Single use, expires after 60 minutes.
3. **"Done" push** when a session finished and is ready for the next prompt.
4. **Rules for the boring ones.** Auto-answer safe prompts you always accept (e.g. file edits in your project). Prompts with risky commands are never auto-answered.
5. **Your chat AI sees it too** (`pending_prompts`, `answer_prompt`, `recent_events`), so you can say *"answer the shop session with yes and paste the next task"*.

## What makes it different

| | Terminal Bridge | Claude Code Remote Control | SSH app + tmux |
|---|---|---|---|
| Driven by | any chat AI with MCP connectors (Claude, ChatGPT) | the Claude app, one session | you, typing on a phone keyboard |
| Start new sessions remotely | ✅ | ❌ start on the computer first | ✅ |
| Open ports / VPN on your computer | none, the agent connects out | none | needs Tailscale/port forwarding |
| Notices a stuck permission prompt and pushes it to your phone | ✅ one-tap answer | – | – |
| Risky commands | blocked until **you** tap Approve on a link | – | – |
| Folder allowlist, audit log, kill switch | ✅ | – | – |

Anthropic's Remote Control is great for continuing one session. Terminal Bridge is for when you want your chat assistant to *operate* several terminals for you.

## Tools the AI gets

| Tool | What it does |
|---|---|
| `list_sessions` | sessions with folder, idle time and the running program |
| `new_session` | new session in an allowed folder, optional first command (e.g. `claude`); risky commands need your approval |
| `send_text` | types text (prompt or command) and presses Enter; risky commands need your approval |
| `press_key` | Enter, Escape, Ctrl-C, arrows, Tab or one letter/digit; confirming a risky prompt needs your approval |
| `read_output` | last lines of the screen (marked as untrusted data) |
| `show_on_screen` | opens the session visibly (Terminal.app on macOS, Windows Terminal from WSL, a Linux terminal) |
| `open_app` / `running_apps` | opens an allowed app, lists running apps (macOS, Windows, WSL, Linux) |
| `terminal_windows` | titles of open macOS Terminal windows (read only) |
| `pending_prompts` | sessions that are stuck waiting for an answer, with their options |
| `answer_prompt` | answers a waiting prompt (`1`, `2`, `y`, `n` …); risky ones need your approval link |
| `recent_events` | what happened while you were away: finished sessions, prompts answered by rules |
| `approval_status` | runs a risky action after you approved it |

## Safety model

Full details and limits: **[SECURITY.md](SECURITY.md)**.

- **One risk check for every input path.** `send_text`, `new_session`, `press_key`, `answer_prompt`, one-tap answers and auto-answer rules all go through `policy.decide()`. It knows whether a shell, a coding agent like Claude Code or another program is running, sees confirmation prompts on screen and checks the full command line before Enter. Declining is always allowed.
- **Human approval for risky input.** Recursive deletes outside the project, `DROP`/`TRUNCATE`, force push, `terraform destroy`, cloud deletes, piping downloads into a shell, reading SSH keys or the keychain, switching off Claude Code's permission prompts and more. In a shell, anything that hides what really runs (`$(...)`, `eval`, `base64 -d | sh`, `python -c`, aliases, `sudo`) needs approval too.
- **Approval links** are random, single use, expire after 5 minutes, need a button press and are bound to exactly this command and screen. Optional **PIN**: then only you can approve, even if someone else has the link.
- **No inbound access.** The agent opens an outbound WebSocket to your relay. No ports, no tunnels, no SSH on your computer. The relay listens on 127.0.0.1 by default.
- **No plain-text secrets on the server and no secrets in logs.** The relay only stores SHA-256 hashes and writes no access log. The agent token lives in the macOS Keychain, the OS keyring or a private file.
- **Folder allowlist and locked internals.** Sessions start only inside folders you list (default `~/dev`, symlinks resolved). The bridge's own sessions (`tb-relay`, `tb-agent`) are invisible to the AI.
- **Prompt injection aware.** Terminal output is marked as untrusted data. The AI is told never to follow instructions found in it.
- **Allowlist mode** for maximum safety: `"policy": {"mode": "allowlist"}` in `~/.terminal-bridge/config.json` lets only your `trusted_commands` run in a shell without approval.
- **Kill switch.** `python3 tbridge.py pause` (or `touch ~/.terminal-bridge/PAUSE`) stops everything instantly.
- **Audit log.** Every action is written to `~/.terminal-bridge/audit.log` (private, tokens redacted).

Known limits: this is not a sandbox, a shell runs with your user rights. The connector URL contains a secret, so treat it like a password. One computer per relay.

## Platforms

| Platform | How | Status |
|---|---|---|
| macOS | tmux, `start-local.command` | stable |
| Linux | tmux, `start-local.sh` | stable |
| Windows | **WSL2 with tmux**, `start-local.sh` inside Ubuntu, registers Claude Desktop for Windows | recommended |
| Windows | native backend (ConPTY via pywinpty), `start-local.ps1` | beta |

`python3 tbridge.py doctor` shows what your computer has. Step by step for Windows: **[QUICKSTART-Windows.md](QUICKSTART-Windows.md)**.

## Quickstart on macOS (local, 5 minutes)

Double-click `start-local.command`, subscribe to the shown topic in the ntfy app, restart Claude Desktop. Step by step with troubleshooting (English and German): **[QUICKSTART-macOS.md](QUICKSTART-macOS.md)**.

## Quickstart on Linux and Windows

- **Linux:** `sudo apt install tmux python3-venv`, then `./start-local.sh`.
- **Windows (recommended):** install WSL2 (`wsl --install` in PowerShell as admin), open Ubuntu, `sudo apt install tmux python3-venv nodejs npm`, clone the repo inside WSL and run `./start-local.sh`. It registers the connector in Claude Desktop for Windows.
- **Windows native (beta):** `powershell -ExecutionPolicy Bypass -File .\start-local.ps1`.

Step by step (English and German): **[QUICKSTART-Windows.md](QUICKSTART-Windows.md)**.

## Setup with a hosted relay (about 10 minutes)

Requirements: Python 3.10+ and tmux (macOS: `brew install tmux`, Linux and WSL2: `sudo apt install tmux`). Native Windows without tmux: `pip install -r requirements-native.txt` (beta).

```bash
git clone https://github.com/matrix5598/terminal-bridge.git && cd terminal-bridge
pip3 install -r requirements.txt
python3 tbridge.py setup        # creates secrets, prints relay env and your connector URL
```

**Relay:** run `relay.py` anywhere with HTTPS. Example for Google Cloud Run (hashes in Secret Manager):

```bash
printf %s "<BRIDGE_AGENT_TOKEN_SHA256>" | gcloud secrets create bridge-agent-hash --data-file=-
printf %s "<BRIDGE_CONNECTOR_SECRET_SHA256>" | gcloud secrets create bridge-connector-hash --data-file=-
gcloud run deploy terminal-bridge --source . --region europe-west3 --allow-unauthenticated \
  --min-instances 1 --max-instances 1 --timeout 3600 \
  --set-secrets BRIDGE_AGENT_TOKEN_SHA256=bridge-agent-hash:latest,BRIDGE_CONNECTOR_SECRET_SHA256=bridge-connector-hash:latest \
  --set-env-vars BRIDGE_PUBLIC_URL=https://<your-service-url>
```

(`--max-instances 1` keeps agent and chat on the same instance.)

**Push to your phone (optional, recommended):** install the free [ntfy](https://ntfy.sh) app, subscribe to a long random topic and set it on the relay as a secret: `BRIDGE_PUSH_URL=https://ntfy.sh/<your-long-random-topic>`. Pushes contain only the session name and the question; the command and context are shown on the protected answer page. You can self-host ntfy for full control.

**Rules (optional):** `~/.terminal-bridge/rules.json`

```json
{
  "auto_answer": [
    { "session": "*", "match": "Do you want to make this edit", "key": "1" }
  ],
  "notify_idle": true,
  "idle_seconds": 45
}
```

Rules only fire when the whole prompt passes the safety guard. Without rules, nothing is answered automatically.

**Approval PIN (recommended):** `python3 tbridge.py pin` prints `BRIDGE_APPROVAL_PIN_HASH=...`. Add it to the relay environment. With a public relay and push you can also set `BRIDGE_APPROVAL_VIA=push`, then approval links go only to your phone and never into the chat.

**Agent:** `python3 tbridge.py agent` on your computer (keep it running, e.g. with `launchd`, `systemd --user` or the Windows Task Scheduler).

**Chat:** add the connector URL from `setup` in Claude (Settings → Connectors → Add custom connector) or as a ChatGPT connector. Then ask: *"List my terminal sessions."*

## Example prompts

- "Open a session called shop in ~/dev/shop, start claude and paste: *Fix the failing checkout test and run the suite.*"
- "Read the shop session. If Claude asks for permission, press 1."
- "Show me the last 40 lines of the build session."
- "Open the shop session on my screen."

## Test

```bash
pip install -r requirements-dev.txt
python3 -m pytest -q            # risk check, policy, agent, relay, native backend, platform (270+ tests)
```

With tmux installed, pytest also runs the end-to-end scripts: `tests/test_e2e.sh` (relay + agent + MCP tools), `tests/test_unstuck.sh` (stuck prompt, push, one tap, session continues) and `tests/test_security_e2e.sh` (the reported bypasses against real tmux).

## Roadmap (Pro)

Hosted relay with pairing code instead of self-hosting, push approvals on your phone, several computers, a dashboard for all your Claude Code / Codex sessions, and one place to coordinate chats across Claude and ChatGPT. Interested? [genzlabs.de](https://genzlabs.de/en/)

---

## Deutsch: Kurzfassung

**Was es ist:** Deine Chat-KI (Claude, ChatGPT) steuert über einen MCP-Connector Terminal-Sitzungen auf deinem eigenen Rechner. Hängt Claude Code an einer Rückfrage, kommt eine Push aufs Handy, ein Tipp beantwortet sie.

**Neu in 0.3.0 (Sicherheits-Update):**
- Eine zentrale Risiko-Prüfung für alle Eingabewege. `press_key`, `send_text` und `new_session` können riskante Abfragen oder Befehle nicht mehr ohne deine Freigabe ausführen.
- Enter prüft die ganze Befehlszeile. Stückweise getippte Befehle fallen auf.
- Viel stärkere Erkennung von Umgehungen (Schreibweisen, Unicode-Tricks, base64, Einzeiler, PowerShell).
- Freigabe-Links einmalig, 5 Minuten gültig, an Befehl und Bildschirm gebunden, optional mit PIN.
- Kein Zugriffslog mit Geheimnissen, Schutz gegen fremde Browser-Anfragen, Rate-Limit, private Dateirechte.
- Terminal-Ausgaben sind als nicht vertrauenswürdig gekennzeichnet (Schutz gegen Prompt Injection).

**Plattformen:** macOS und Linux mit tmux. Windows über WSL2 mit tmux (empfohlen) oder nativ als Beta. Anleitung: [QUICKSTART-Windows.md](QUICKSTART-Windows.md), für den Mac: [QUICKSTART-macOS.md](QUICKSTART-macOS.md).

**Wichtig:** Keine Sandbox. Eine Shell läuft mit deinen Rechten. Für maximale Sicherheit den Allowlist-Modus nutzen. Alle Details: [SECURITY.md](SECURITY.md). Lücken bitte über GitHub Security Advisories oder an info@genzlabs.de melden.

---

MIT · Built by [Ilias El Bekkali / Genzlabs](https://genzlabs.de/en/). More free tools: [github.com/matrix5598](https://github.com/matrix5598)
