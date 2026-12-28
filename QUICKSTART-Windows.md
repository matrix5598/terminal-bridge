# Quickstart on Windows

> Deutsch weiter unten / German version below.

There are two ways. **WSL2 with tmux is recommended**: it is the same tested setup as on macOS and Linux, sessions keep running when the agent restarts and every feature works. The native backend runs without WSL but is a beta.

## Option A: WSL2 with tmux (recommended)

### Step 1: Install WSL2
Open PowerShell **as administrator**:
```powershell
wsl --install
```
Restart Windows if asked. Open **Ubuntu** from the start menu and create your Linux user.

### Step 2: Tools inside Ubuntu
```bash
sudo apt update && sudo apt install -y tmux python3-venv git nodejs npm
```
Node.js is needed for `npx mcp-remote`, which connects Claude Desktop to the bridge. Install Claude Code inside WSL as well if you want to run it there.

### Step 3: Get the code (inside WSL, not under /mnt/c)
```bash
mkdir -p ~/dev && git clone https://github.com/matrix5598/terminal-bridge.git ~/dev/terminal-bridge
```
Keep your projects in the Linux file system (for example `~/dev`). It is much faster than `/mnt/c` and the folder allowlist works as expected.

### Step 4: Start it
```bash
~/dev/terminal-bridge/start-local.sh
```
What happens:
1. A Python environment is created in `~/.terminal-bridge/venv`.
2. Secrets are created once and stored in `~/.terminal-bridge` with mode 600. Optionally you choose an approval PIN.
3. Relay and agent start in the tmux sessions `tb-relay` and `tb-agent`, bound to 127.0.0.1 only.
4. Claude Desktop for Windows gets a `terminal-bridge` entry that starts the connector through `wsl.exe` (a backup of your config is saved first).

### Step 5: Restart Claude Desktop
Quit Claude Desktop completely (tray icon, then Quit) and open it again. Ask: *"List my terminal sessions."*

### Daily use
- Watch a session: `tmux attach -t <name>` inside Ubuntu. `show_on_screen` opens it in Windows Terminal.
- Pause: `python3 ~/dev/terminal-bridge/tbridge.py pause` (resume: `resume`).
- After a Windows restart: open Ubuntu and run `start-local.sh` again. Existing secrets are reused.
- Check your setup: `python3 ~/dev/terminal-bridge/tbridge.py doctor`.

## Option B: Native Windows (beta)

No WSL and no tmux. The agent starts PowerShell sessions itself in a pseudo terminal (ConPTY via `pywinpty`) and renders the screen with `pyte`.

Limits of the beta:
- Sessions live only as long as the agent runs. Restarting the agent ends them.
- `show_on_screen` cannot attach a window. Use `read_output`.
- Detecting which program runs in a session needs `psutil` (installed by the script). Without it every session counts as a shell, so checks are stricter.

Steps:
1. Install Python 3.10 or newer (`winget install Python.Python.3.12`) and Node.js (`winget install OpenJS.NodeJS.LTS`).
2. `git clone https://github.com/matrix5598/terminal-bridge.git $HOME\dev\terminal-bridge`
3. In PowerShell: `powershell -ExecutionPolicy Bypass -File $HOME\dev\terminal-bridge\start-local.ps1`
4. Restart Claude Desktop completely and ask: *"List my terminal sessions."*

Stop the background processes: `Get-Process python | Where-Object { $_.Path -like "*\.terminal-bridge\venv\*" } | Stop-Process`

## Troubleshooting
| Problem | Fix |
|---|---|
| `tmux is missing` | Inside Ubuntu: `sudo apt install tmux` |
| Claude Desktop shows no tools | Quit it from the tray icon and reopen. In Ubuntu, `tmux ls` must show `tb-relay` and `tb-agent`. |
| `npx: command not found` in the Claude Desktop log | Install Node.js inside WSL: `sudo apt install nodejs npm` |
| Folder not allowed | Projects must be inside `allowed_roots` in `~/.terminal-bridge/config.json` (default `~/dev`). |
| `Blocked for safety` | Working as intended. Open the link yourself and approve, or deny. |

---

# Schnellstart unter Windows (Deutsch)

Es gibt zwei Wege. **Empfohlen ist WSL2 mit tmux**: das ist dasselbe getestete Setup wie auf Mac und Linux, Sitzungen laufen weiter, wenn der Agent neu startet, und alle Funktionen gehen. Das native Backend läuft ohne WSL, ist aber Beta.

## Weg A: WSL2 mit tmux (empfohlen)

1. **WSL2 installieren:** PowerShell **als Administrator** öffnen und `wsl --install` ausführen. Falls gefragt, Windows neu starten. Danach **Ubuntu** im Startmenü öffnen und einen Linux-Benutzer anlegen.
2. **Werkzeuge in Ubuntu:** `sudo apt update && sudo apt install -y tmux python3-venv git nodejs npm`
3. **Code holen (in WSL, nicht unter /mnt/c):** `mkdir -p ~/dev && git clone https://github.com/matrix5598/terminal-bridge.git ~/dev/terminal-bridge`. Projekte am besten auch unter `~/dev` ablegen.
4. **Starten:** `~/dev/terminal-bridge/start-local.sh`. Das Skript legt die Python-Umgebung an, erzeugt die Schlüssel (Dateirechte 600, optional mit Freigabe-PIN), startet Relay und Agent in tmux (nur 127.0.0.1) und trägt den Connector in Claude Desktop für Windows ein. Vorher wird deine Konfiguration gesichert.
5. **Claude Desktop neu starten:** über das Tray-Symbol komplett beenden und neu öffnen. Dann fragen: *„Zeig meine Terminal-Sessions.“*

Im Alltag: Session ansehen mit `tmux attach -t <name>`, `show_on_screen` öffnet sie im Windows Terminal. Pausieren mit `python3 ~/dev/terminal-bridge/tbridge.py pause`. Nach einem Neustart von Windows Ubuntu öffnen und `start-local.sh` erneut starten. Setup prüfen mit `tbridge.py doctor`.

## Weg B: Windows nativ (Beta)

Ohne WSL und ohne tmux. Der Agent startet PowerShell-Sitzungen selbst (ConPTY über `pywinpty`).

Grenzen der Beta: Sitzungen enden, wenn der Agent beendet wird. `show_on_screen` kann kein Fenster öffnen, nutze `read_output`. Ohne `psutil` gilt jede Sitzung als Shell, dann wird strenger geprüft.

1. Python 3.10 oder neuer (`winget install Python.Python.3.12`) und Node.js (`winget install OpenJS.NodeJS.LTS`) installieren.
2. `git clone https://github.com/matrix5598/terminal-bridge.git $HOME\dev\terminal-bridge`
3. In PowerShell: `powershell -ExecutionPolicy Bypass -File $HOME\dev\terminal-bridge\start-local.ps1`
4. Claude Desktop komplett neu starten und fragen: *„Zeig meine Terminal-Sessions.“*

## Wenn etwas hakt
| Problem | Lösung |
|---|---|
| `tmux is missing` | In Ubuntu: `sudo apt install tmux` |
| Claude Desktop zeigt keine Tools | Über das Tray-Symbol beenden und neu öffnen. In Ubuntu muss `tmux ls` die Sitzungen `tb-relay` und `tb-agent` zeigen. |
| `npx: command not found` | Node.js in WSL installieren: `sudo apt install nodejs npm` |
| Ordner nicht erlaubt | Projekte müssen in `allowed_roots` in `~/.terminal-bridge/config.json` liegen (Standard `~/dev`). |
| `Blocked for safety` | So gewollt. Link selbst öffnen und freigeben oder ablehnen. |
