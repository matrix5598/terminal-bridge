# Quickstart on macOS (local mode, 5 steps)

Local mode runs everything on your Mac. Claude Desktop controls your terminals, and your phone gets a push when Claude Code is waiting for you. Nothing is reachable from the internet.

> Deutsch weiter unten / German version below.

## Before you start
- macOS with [Homebrew](https://brew.sh) and Python 3.10+
- [Claude Desktop](https://claude.ai/download) and [Claude Code](https://docs.claude.com/en/docs/claude-code) installed
- The free [ntfy](https://ntfy.sh) app on your phone (iOS or Android)

## Step 1: Get the code
```bash
git clone https://github.com/matrix5598/terminal-bridge.git ~/dev/terminal-bridge
```

## Step 2: Close other Claude Code windows for the same project
Quit any Claude Code that already runs in the project folder (press `Ctrl+C` twice). Otherwise two sessions edit the same files.

## Step 3: Start it
Double-click `start-local.command` in Finder. If macOS warns you, right-click it and choose **Open**.

Or start it with a project, so it opens Claude Code there right away:
```bash
~/dev/terminal-bridge/start-local.command ~/dev/my-project my-project "Read START.md and work through it."
```

What happens:
1. tmux, asciinema and the Python packages are installed if missing.
2. Secrets are created once and stored only in the macOS Keychain. If macOS asks whether `security` may access the Keychain, click **Always Allow**. On the first run you can choose an optional approval PIN (only its hash is stored). Press Enter to skip.
3. Relay and agent start in tmux sessions `tb-relay` and `tb-agent`, bound to 127.0.0.1 only.
4. Claude Desktop gets a `terminal-bridge` entry (a backup of your config is saved first).
5. If you passed a project, Claude Code starts there in a recorded tmux session and opens in a Terminal window.

At the end the window shows a line **Phone push** with a topic that starts with `gz-tb-`.

## Step 4: Get pushes on your phone (ntfy)
The topic is shown at the end of the script. You can show it again any time:
```bash
security find-generic-password -s terminal-bridge-ntfy -w
```
The output is one line starting with `gz-tb-`. That is your private topic. If macOS asks for access, click **Allow**.

In the ntfy app:
1. Tap **+** (bottom right).
2. Enter the `gz-tb-…` line as **Topic name**. Easiest: copy it on the Mac and paste it on the iPhone via Universal Clipboard.
3. Leave **Use another server** off (the default server is ntfy.sh).
4. Tap **Subscribe**.

Keep the topic private. Anyone who knows it can read your pushes.

## Step 5: Restart Claude Desktop once
Quit Claude Desktop with `Cmd+Q` and open it again. Now ask: *"List my terminal sessions."*

## Approvals
If the AI wants to run something risky, or to confirm a risky Claude Code prompt, it gets **Blocked for safety** and shows you a link. Open it yourself, check the command and tap **Approve** or **Deny**. Never let the AI open it for you. Your existing `~/.terminal-bridge/config.json` is kept when you start the script again (set `TB_ROOTS=~/dev` to rewrite it).

## Daily use
- Watch a session: `tmux attach -t <name>` (leave it running: `Ctrl+b`, then `d`)
- Pause the bridge: `python3 ~/dev/terminal-bridge/tbridge.py pause` (resume: `resume`)
- Start again after a reboot: double-click `start-local.command` again. Existing secrets are reused.

## Troubleshooting
| Problem | Fix |
|---|---|
| `tb-relay not found` | Old version of the script (zsh reads `=name` as a command). Run `git pull` and start again. |
| Claude Desktop shows no terminal-bridge tools | Quit with `Cmd+Q` and reopen. Check `tmux ls` shows `tb-relay` and `tb-agent`. |
| `Agent not connected` | `tmux attach -t tb-agent` and read the error. Usually the relay was not running: start the script again. |
| No push on the phone | Topic typed wrong. Show it again with the `security` command above and re-subscribe. |
| The bridge cannot control my open Terminal window | By design. Only tmux sessions can be driven. Let the bridge start one with `new_session`; `show_on_screen` makes it visible. |
| An app does not open | `open_app` only opens apps on the allow list. Add yours to `allowed_apps` in `~/.terminal-bridge/config.json`. |

Phone one-tap answers need a public relay (Cloud Run, see README). In local mode the answer page works on the Mac only, the push still reaches your phone.

---

# Schnellstart auf dem Mac (lokaler Modus, 5 Schritte)

Im lokalen Modus läuft alles auf deinem Mac. Claude Desktop steuert deine Terminals, und dein Handy bekommt eine Push, sobald Claude Code auf dich wartet. Von außen ist nichts erreichbar.

## Vorher
- macOS mit Homebrew und Python 3.10 oder neuer
- Claude Desktop und Claude Code installiert
- Die kostenlose App ntfy auf dem Handy

## Schritt 1: Code holen
```bash
git clone https://github.com/matrix5598/terminal-bridge.git ~/dev/terminal-bridge
```

## Schritt 2: Andere Claude Code Fenster im selben Projekt schließen
Läuft im Projektordner schon Claude Code, beende es mit zweimal `Ctrl+C`. Sonst bearbeiten zwei Sessions dieselben Dateien.

## Schritt 3: Starten
Im Finder doppelt auf `start-local.command` klicken. Warnt macOS, Rechtsklick und **Öffnen** wählen.

Oder direkt mit Projekt starten:
```bash
~/dev/terminal-bridge/start-local.command ~/dev/mein-projekt mein-projekt "Lies START.md und arbeite es ab."
```

Das passiert:
1. tmux, asciinema und die Python-Pakete werden installiert, falls sie fehlen.
2. Die Schlüssel werden einmal erzeugt und nur im macOS-Schlüsselbund gespeichert. Fragt macOS, ob `security` zugreifen darf, auf **Immer erlauben** klicken. Beim ersten Start kannst du eine optionale Freigabe-PIN wählen (gespeichert wird nur ihr Hash). Mit Enter überspringen.
3. Relay und Agent starten in den tmux-Sessions `tb-relay` und `tb-agent`, nur auf 127.0.0.1.
4. Claude Desktop bekommt den Eintrag `terminal-bridge`. Vorher wird deine Konfiguration gesichert.
5. Mit Projekt startet Claude Code dort in einer aufgezeichneten tmux-Session und öffnet sich im Terminal.

Am Ende steht im Fenster die Zeile **Phone push** mit einem Thema, das mit `gz-tb-` beginnt.

## Schritt 4: Push aufs Handy (ntfy)
Das Thema zeigt das Skript ganz am Ende im Terminal-Fenster an. Du kannst es aber auch jederzeit direkt abfragen:
```bash
security find-generic-password -s terminal-bridge-ntfy -w
```
Heraus kommt eine Zeile, die mit `gz-tb-` beginnt. Das ist dein Thema. Es wird beim ersten Durchlauf erzeugt und im Schlüsselbund gespeichert. Fragt macOS nach Zugriff, klick auf **Erlauben**.

So abonnierst du es in der ntfy-App:
1. Unten rechts auf **+** tippen.
2. Bei **Topic name** die `gz-tb-…`-Zeile eintragen. Am einfachsten kopierst du sie vom Mac aufs iPhone, zum Beispiel über die gemeinsame Zwischenablage.
3. **Use another server** aus lassen, dann gilt ntfy.sh.
4. **Subscribe** tippen.

Das Thema nicht weitergeben. Wer es kennt, kann deine Pushes mitlesen.

## Schritt 5: Claude Desktop einmal neu starten
Mit `Cmd+Q` beenden und neu öffnen. Dann fragen: *„Zeig meine Terminal-Sessions.“*

## Freigaben
Will die KI etwas Riskantes ausführen oder eine riskante Rückfrage von Claude Code bestätigen, bekommt sie **Blocked for safety** und zeigt dir einen Link. Öffne ihn selbst, prüfe den Befehl und tippe auf **Approve** oder **Deny**. Lass die KI den Link nie selbst öffnen. Deine vorhandene `~/.terminal-bridge/config.json` bleibt beim erneuten Start erhalten (mit `TB_ROOTS=~/dev` wird sie neu geschrieben).

## Im Alltag
- Session ansehen: `tmux attach -t <name>` (laufen lassen und verlassen: `Ctrl+b`, dann `d`)
- Bridge pausieren: `python3 ~/dev/terminal-bridge/tbridge.py pause` (weiter: `resume`)
- Nach einem Neustart: wieder doppelt auf `start-local.command` klicken. Vorhandene Schlüssel werden wiederverwendet.

## Wenn etwas hakt
| Problem | Lösung |
|---|---|
| `tb-relay not found` | Alte Skriptversion (zsh liest `=name` als Befehl). `git pull` und neu starten. |
| Claude Desktop zeigt keine terminal-bridge Tools | Mit `Cmd+Q` beenden und neu öffnen. `tmux ls` muss `tb-relay` und `tb-agent` zeigen. |
| `Agent not connected` | `tmux attach -t tb-agent` und Fehler lesen. Meist lief das Relay nicht: Skript neu starten. |
| Keine Push auf dem Handy | Thema falsch abgetippt. Mit dem `security`-Befehl oben anzeigen und neu abonnieren. |
| Mein offenes Terminal-Fenster lässt sich nicht steuern | So gewollt. Gesteuert werden nur tmux-Sessions. Die Bridge startet eine mit `new_session`, `show_on_screen` macht sie sichtbar. |
| Eine App öffnet sich nicht | `open_app` öffnet nur Apps aus der Erlaubt-Liste. Eigene Apps in `allowed_apps` in `~/.terminal-bridge/config.json` eintragen. |

Antworten per Tipp direkt vom Handy brauchen ein öffentliches Relay (Cloud Run, siehe README). Lokal funktioniert die Antwortseite nur am Mac, die Push kommt trotzdem aufs Handy.
