# HANDOFF · Terminal Bridge

For the next session (human or AI) that picks this repo up.

## What it is
Claude or ChatGPT drives tmux sessions on your own computer through an MCP connector. A watcher notices when Claude Code is stuck on a prompt and pushes it to your phone (ntfy).

## Parts
| File | Role |
|---|---|
| `relay.py` | MCP endpoint `/mcp/<secret>` plus WebSocket `/agent`. Stores only SHA-256 hashes of secrets. Approval and answer pages. |
| `agent.py` | Runs on the computer. Executes tmux operations, `open_app`, `running_apps`, `terminal_windows`. Audit log in `~/.terminal-bridge/audit.log`. |
| `watcher.py` | Detects permission prompts, y/n questions and idle sessions. |
| `guard.py` | Blocks risky commands unless the user approves via link. |
| `start-local.command` | One-click local mode on macOS (relay + agent in tmux, Keychain secrets, Claude Desktop entry, optional recorded Claude Code session). |
| `tbridge.py` | `setup`, `agent`, `relay`, `pause`, `resume`. |

## Modes
- **Local (macOS):** `start-local.command`. Relay on 127.0.0.1:8787. Claude Desktop connects via `npx mcp-remote` through `~/.terminal-bridge/mcp-local.sh`, which reads the secret from the Keychain at runtime. See [QUICKSTART-macOS.md](QUICKSTART-macOS.md).
- **Hosted:** relay on Cloud Run with hashes in Secret Manager, agent on the computer. Needed for phone one-tap answers and claude.ai web/mobile. See README.

## Secrets
Keychain services: `terminal-bridge` (agent token), `terminal-bridge-connector` (MCP path secret), `terminal-bridge-ntfy` (push topic). Nothing is written in plain text to files or logs.

## Known limits
- Only tmux sessions can be controlled. Plain Terminal windows are read-only (`terminal_windows` lists them).
- `open_app` only opens apps on the allow list (`allowed_apps` in `~/.terminal-bridge/config.json`).
- zsh: never write `-t =name` unquoted (zsh expands `=name` to a command path). Fixed in v0.2.

## Changelog
- **v0.2:** `start-local.command` (local mode), `open_app`, `running_apps`, `terminal_windows`, zsh quoting fix, ntfy topic always shown, QUICKSTART-macOS (EN/DE).
- **v0.1:** relay, agent, watcher, guard, push with one-tap answers.

## Tests
`python3 tests/test_watcher.py` · `bash tests/test_e2e.sh` · `bash tests/test_unstuck.sh`
