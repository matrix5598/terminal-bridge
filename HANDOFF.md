# HANDOFF · Terminal Bridge

For the next session (human or AI) that picks this repo up.

## What it is
Claude or ChatGPT drives terminal sessions on your own computer through an MCP connector. A watcher notices when Claude Code is stuck on a prompt and pushes it to your phone (ntfy).

## Parts
| File | Role |
|---|---|
| `relay.py` | MCP endpoint `/mcp/<secret>` plus WebSocket `/agent`. Stores only SHA-256 hashes of secrets. Approval page (optional PIN) and one-tap answer page. No access log. |
| `agent.py` | Runs on the computer. Executes the tool operations through a backend. Every input goes through `policy.decide()`. Audit log in `~/.terminal-bridge/audit.log`. |
| `policy.py` | The one central risk decision for all input paths (text, keys, prompts, command line before Enter). Config under `policy` in `config.json`. |
| `guard.py` | Risk check (normalisation, command parsing, deny rules, shell heuristics). Also works as a Claude Code PreToolUse hook. |
| `backends.py` | `TmuxBackend` (macOS, Linux, WSL2) and `NativeBackend` (beta, ConPTY/ptyprocess + pyte). Platform detection. |
| `watcher.py` | Detects permission prompts, y/n questions and idle sessions. |
| `version.py` | Single source of the version number. |
| `start-local.command` | One-click local mode on macOS (Keychain secrets, Claude Desktop entry). |
| `start-local.sh` | Local mode on Linux and WSL2 (private files, Claude Desktop for Windows through `wsl.exe`). |
| `start-local.ps1` | Local mode on native Windows (beta). |
| `tbridge.py` | `setup`, `agent`, `relay`, `pin`, `doctor`, `pause`, `resume`, `version`. |

## Modes
- **Local:** relay on 127.0.0.1:8787, Claude Desktop connects via a pinned `npx mcp-remote` wrapper that reads the secret at runtime. See [QUICKSTART-macOS.md](QUICKSTART-macOS.md) and [QUICKSTART-Windows.md](QUICKSTART-Windows.md).
- **Hosted:** relay on Cloud Run with hashes in Secret Manager, agent on the computer. Needed for phone one-tap answers and claude.ai web/mobile. See README.

## Security
See [SECURITY.md](SECURITY.md). Rule for changes: every new way to send input to a terminal must call `gate()` / `policy.decide()`. Add a test in `tests/` for every new bypass idea.

## Secrets
macOS Keychain services: `terminal-bridge` (agent token), `terminal-bridge-connector` (MCP path secret), `terminal-bridge-ntfy` (push topic), `terminal-bridge-pin-hash` (optional). Linux/WSL/Windows: files with mode 600 in `~/.terminal-bridge`. Nothing secret is written to logs.

## Known limits
- Only sessions started through the bridge can be controlled. Plain Terminal windows are read-only (`terminal_windows`, macOS).
- `open_app` only opens apps on the allow list (`allowed_apps` in `config.json`).
- zsh: never write `-t =name` unquoted (zsh expands `=name` to a command path). Fixed in v0.2.
- Not a sandbox, see SECURITY.md.

## Changelog
See [CHANGELOG.md](CHANGELOG.md). Current: 0.3.0 (security update, Windows and Linux).

## Tests
`python3 -m pytest -q` (runs the shell end-to-end tests too when tmux is installed).
