# Terminal Bridge: local start on native Windows (BETA, no WSL). Genzlabs, MIT.
# Recommended on Windows is WSL2 with tmux (see README). This script uses the native backend
# (ConPTY via pywinpty). Sessions live only while the agent runs.
# Run in PowerShell:  powershell -ExecutionPolicy Bypass -File .\start-local.ps1
$ErrorActionPreference = "Stop"
$TB = Split-Path -Parent $MyInvocation.MyCommand.Path
$D = Join-Path $env:USERPROFILE ".terminal-bridge"
$Venv = Join-Path $D "venv"
$Py = Join-Path $Venv "Scripts\python.exe"
$McpRemote = if ($env:TB_MCP_REMOTE_VERSION) { $env:TB_MCP_REMOTE_VERSION } else { "0.18.4" }   # pinned (supply chain)
Write-Host "== Terminal Bridge: local start (Windows native, beta) =="

New-Item -ItemType Directory -Force -Path $D | Out-Null
# only the current user may read the folder
icacls $D /inheritance:r /grant:r "$($env:USERNAME):(OI)(CI)F" | Out-Null

if (-not (Test-Path $Py)) {
    $sys = Get-Command py -ErrorAction SilentlyContinue
    if (-not $sys) { $sys = Get-Command python -ErrorAction SilentlyContinue }
    if (-not $sys) { throw "Python 3.10+ is missing. Install it from python.org or: winget install Python.Python.3.12" }
    & $sys.Source -m venv $Venv
}
& $Py -m pip install -q -r (Join-Path $TB "requirements.txt") -r (Join-Path $TB "requirements-native.txt")

function New-Secret { & $Py -c "import secrets;print(secrets.token_urlsafe(32))" }
function Get-Secret($name) {
    $f = Join-Path $D $name
    if (-not (Test-Path $f) -or -not (Get-Content $f -Raw)) { New-Secret | Set-Content -NoNewline -Encoding ascii $f }
    (Get-Content $f -Raw).Trim()
}
function Get-Sha($s) { & $Py -c "import hashlib,sys;print(hashlib.sha256(sys.argv[1].encode()).hexdigest())" $s }

$Agent = Get-Secret "token"
$Conn = Get-Secret "connector"
$TopicFile = Join-Path $D "ntfy-topic"
if (-not (Test-Path $TopicFile)) { ("gz-tb-" + ((New-Secret) -replace '[^a-zA-Z0-9]', '').Substring(0, 28)) | Set-Content -NoNewline -Encoding ascii $TopicFile }
$Topic = (Get-Content $TopicFile -Raw).Trim()
$PinFile = Join-Path $D "pin-hash"
if (-not (Test-Path $PinFile)) {
    Write-Host "Optional: choose an approval PIN (4 to 12 digits). Even if someone or the AI gets an approval link, only you can approve."
    & $Py -c "import sys; sys.path.insert(0, sys.argv[1]); import tbridge; p = tbridge.ask_pin(); print(tbridge.make_pin_hash(p) if p else '')" $TB | Set-Content -NoNewline -Encoding ascii $PinFile
}
$PinHash = (Get-Content $PinFile -Raw -ErrorAction SilentlyContinue)
if ($PinHash) { $PinHash = $PinHash.Trim() } else { $PinHash = "" }

$Cfg = Join-Path $D "config.json"
if (-not (Test-Path $Cfg) -or $env:TB_ROOTS) {
    $roots = if ($env:TB_ROOTS) { $env:TB_ROOTS } else { "~/dev" }
    @{ relay = "ws://127.0.0.1:8787/agent"; allowed_roots = @($roots); max_text = 8000; backend = "native"; policy = @{ mode = "guard" } } |
        ConvertTo-Json -Depth 4 | Set-Content -Encoding utf8 $Cfg
}

# relay and agent as hidden background processes, bound to 127.0.0.1
$env:BRIDGE_AGENT_TOKEN_SHA256 = Get-Sha $Agent
$env:BRIDGE_CONNECTOR_SECRET_SHA256 = Get-Sha $Conn
$env:BRIDGE_APPROVAL_PIN_HASH = $PinHash
$env:BRIDGE_PUSH_URL = "https://ntfy.sh/$Topic"
$env:HOST = "127.0.0.1"; $env:PORT = "8787"
$relayLog = Join-Path $D "relay.log"; $agentLog = Join-Path $D "agent.log"
Start-Process -FilePath $Py -ArgumentList "relay.py" -WorkingDirectory $TB -WindowStyle Hidden -RedirectStandardOutput $relayLog -RedirectStandardError "$relayLog.err"
Start-Sleep -Seconds 2
Remove-Item Env:BRIDGE_AGENT_TOKEN_SHA256, Env:BRIDGE_CONNECTOR_SECRET_SHA256, Env:BRIDGE_APPROVAL_PIN_HASH, Env:BRIDGE_PUSH_URL
Start-Process -FilePath $Py -ArgumentList "agent.py" -WorkingDirectory $TB -WindowStyle Hidden -RedirectStandardOutput $agentLog -RedirectStandardError "$agentLog.err"

# Claude Desktop: wrapper reads the connector secret at runtime
$Wrapper = Join-Path $D "mcp-local.ps1"
@"
`$S = (Get-Content -Raw '$D\connector').Trim()
npx -y mcp-remote@$McpRemote "http://127.0.0.1:8787/mcp/`$S" --allow-http
"@ | Set-Content -Encoding utf8 $Wrapper
$ClaudeCfg = Join-Path $env:APPDATA "Claude\claude_desktop_config.json"
New-Item -ItemType Directory -Force -Path (Split-Path $ClaudeCfg) | Out-Null
if (Test-Path $ClaudeCfg) { Copy-Item $ClaudeCfg "$ClaudeCfg.bak-$(Get-Date -Format yyyyMMddHHmmss)" } else { "{}" | Set-Content -Encoding utf8 $ClaudeCfg }
& $Py -c @"
import json, sys
p, w = sys.argv[1], sys.argv[2]
c = json.load(open(p, encoding='utf-8-sig'))
c.setdefault('mcpServers', {}).setdefault('terminal-bridge', {'command': 'powershell', 'args': ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', w]})
json.dump(c, open(p, 'w', encoding='utf-8'), indent=2)
"@ $ClaudeCfg $Wrapper

Write-Host ""
Write-Host "OK. Relay and agent run in the background (logs in $D)."
Write-Host "Phone push: subscribe to this ntfy topic (keep it private): $Topic"
Write-Host "Quit Claude Desktop completely (tray icon > Quit) and open it again. Then ask: 'List my terminal sessions.'"
Write-Host "Stop: Get-Process python | Where-Object { `$_.Path -eq '$Py' } | Stop-Process"
