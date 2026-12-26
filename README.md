<div align="center">

# Terminal Bridge

**Your Claude Code never waits on you again.**

Claude Code stops at *"Do you want to proceed? 1. Yes / 2. No"* and you are not at your desk. Hours lost. Terminal Bridge notices it, sends a push to your phone with the answer buttons, and your session keeps going after one tap. Or your chat AI (Claude, ChatGPT) answers for you by your rules, and can start sessions, paste prompts and read the output.

[![License: MIT](https://img.shields.io/badge/license-MIT-black)](LICENSE)
[![By Genzlabs](https://img.shields.io/badge/by-genzlabs.de-ff6b00)](https://genzlabs.de/en/)

</div>

---

## Why

You are away from your laptop. In the Claude app you plan the next step, but the work has to happen in a terminal on your Mac: paste this prompt into Claude Code, press 1 to approve, check the tests. Copying blocks of text between devices is the bottleneck.

Terminal Bridge turns your computer into a tool your chat AI can use:

```
You (phone, Claude/ChatGPT app)
   │  "Open a session in ~/dev/shop, start claude and paste this prompt"
   ▼
Chat AI ── MCP connector ──► Relay (your Cloud Run / VPS) ◄── outbound WebSocket ── Agent (your Mac) ──► tmux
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

1. **Push to your phone** the moment a session waits: *"shop: waiting for you – Do you want to proceed?"*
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
| `list_sessions` | tmux sessions with folder and idle time |
| `new_session` | new session in an allowed folder, optional first command (e.g. `claude`) |
| `send_text` | types text (prompt or command) and presses Enter |
| `press_key` | Enter, Escape, Ctrl-C, arrows, Tab or one letter/digit (answer "1/2/y/n") |
| `read_output` | last lines of the screen |
| `show_on_screen` | opens the session in Terminal.app so you see it when you are back |
| `pending_prompts` | sessions that are stuck waiting for an answer, with their options |
| `answer_prompt` | answers a waiting prompt (`1`, `2`, `y`, `n` …); risky ones need your approval link |
| `recent_events` | what happened while you were away: finished sessions, prompts answered by rules |
| `approval_status` | runs a risky action after you approved it |

## Safety model

- **No inbound access.** The agent opens an outbound WebSocket to your relay. No ports, no tunnels, no SSH on your computer.
- **No plain-text secrets on the server.** The relay only stores SHA-256 hashes of the agent token and the connector secret. The agent token lives in the macOS Keychain (or a `chmod 600` file).
- **Folder allowlist.** Sessions can only start inside folders you list (default `~/dev`).
- **Human approval for risky input.** `rm -rf` on wide paths, `DROP`/`TRUNCATE`, force-push to main, `terraform destroy`, piping downloads into a shell and more are blocked. The AI gets a one-time link that only works with a button press (POST), expires after 5 minutes and is single use.
- **Kill switch.** `python3 tbridge.py pause` (or `touch ~/.terminal-bridge/PAUSE`) stops everything instantly.
- **Audit log.** Every action is written to `~/.terminal-bridge/audit.log`.

Known limits (beta): the connector URL contains a secret, so treat it like a password; one computer per relay; approval links are shown in the chat, so open them yourself. OAuth sign-in and phone push approvals are on the roadmap.

## Quickstart on macOS (local, 5 minutes)

Double-click `start-local.command`, subscribe to the shown topic in the ntfy app, restart Claude Desktop. Step by step with troubleshooting (English and German): **[QUICKSTART-macOS.md](QUICKSTART-macOS.md)**.

## Setup with a hosted relay (about 10 minutes)

Requirements: macOS or Linux, Python 3.10+, tmux (`brew install tmux`).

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

**Agent:** `python3 tbridge.py agent` on your computer (keep it running, e.g. with `launchd`).

**Chat:** add the connector URL from `setup` in Claude (Settings → Connectors → Add custom connector) or as a ChatGPT connector. Then ask: *"List my terminal sessions."*

## Example prompts

- "Open a session called shop in ~/dev/shop, start claude and paste: *Fix the failing checkout test and run the suite.*"
- "Read the shop session. If Claude asks for permission, press 1."
- "Show me the last 40 lines of the build session."
- "Open the shop session on my screen."

## Test

```bash
python3 tests/test_watcher.py   # prompt and idle detection (10 checks)
./tests/test_e2e.sh             # relay + agent + MCP tools (9 checks)
./tests/test_unstuck.sh         # stuck prompt -> push -> one tap -> session continues (13 checks)
```

## Roadmap (Pro)

Hosted relay with pairing code instead of self-hosting, push approvals on your phone, several computers, a dashboard for all your Claude Code / Codex sessions, and one place to coordinate chats across Claude and ChatGPT. Interested? [genzlabs.de](https://genzlabs.de/en/)

---

MIT · Built by [Ilias El Bekkali / Genzlabs](https://genzlabs.de/en/). More free tools: [github.com/matrix5598](https://github.com/matrix5598)
