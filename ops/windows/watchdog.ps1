# Gleaner watchdog - keeps the app (and its tunnel, if you run one) alive on Windows.
# Registered by install-tasks.ps1 as "Gleaner Watchdog" (every 5 min + at logon).
#
# Probe cheaply FIRST, act only on pieces that are actually down. Two modes:
#   -Controller <script>  hand restarts to your own service controller, called as
#                         `<script> start -Service <AppService>|<TunnelService>`
#   (no controller)       start `python -m gleaner --serve` and, when
#                         ops\cloudflared-config.yml exists, `cloudflared tunnel run`
# Never capture controller output: its Start-Process children hold inherited
# pipes open (the '| Out-Null' form once wedged a watchdog task for 8+ hours).
#
# Settings come from, in order: a parameter, a GLEANER_WATCHDOG_* line in the
# repo's .env, then the defaults below. The .env route lets a task registered
# with no arguments pick up machine-specific values.
#
# Safe to run by hand:  powershell -ExecutionPolicy Bypass -File watchdog.ps1

param(
    [int]$Port = 0,
    [string]$Tunnel = '',
    [string]$Controller = '',
    [string]$AppService = '',
    [string]$TunnelService = '',
    [string]$Python = ''
)

$ErrorActionPreference = 'Continue'

$Root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$TunnelConfig = Join-Path $Root 'ops\cloudflared-config.yml'
$LogDir = Join-Path $PSScriptRoot 'logs'
$LogFile = Join-Path $LogDir 'watchdog.log'

function Get-DotEnv {
    param([string]$Name)
    $envFile = Join-Path $Root '.env'
    if (-not (Test-Path $envFile)) { return '' }
    foreach ($line in Get-Content $envFile) {
        $t = $line.Trim()
        if ($t.StartsWith('#') -or -not $t.Contains('=')) { continue }
        $k, $v = $t.Split('=', 2)
        if ($k.Trim() -eq $Name) { return $v.Trim().Trim('"').Trim("'") }
    }
    return ''
}

function Resolve-Setting {
    param([string]$Given, [string]$Key, [string]$Default)
    if ($Given) { return $Given }
    $fromEnv = Get-DotEnv "GLEANER_WATCHDOG_$Key"
    if ($fromEnv) { return $fromEnv }
    return $Default
}

$defaultPython = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $defaultPython)) { $defaultPython = 'python' }

$Port = [int](Resolve-Setting $(if ($Port) { "$Port" } else { '' }) 'PORT' '7778')
$Tunnel = Resolve-Setting $Tunnel 'TUNNEL' 'gleaner'
$Controller = Resolve-Setting $Controller 'CONTROLLER' ''
$AppService = Resolve-Setting $AppService 'APP_SERVICE' 'gleaner'
$TunnelService = Resolve-Setting $TunnelService 'TUNNEL_SERVICE' 'gleaner-tunnel'
$Python = Resolve-Setting $Python 'PYTHON' $defaultPython

function Write-Log {
    param([string]$Message)
    if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }
    Add-Content -Path $LogFile -Value ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message)
}

function Rotate-Log {
    if ((Test-Path $LogFile) -and ((Get-Item $LogFile).Length -gt 512KB)) {
        $tail = Get-Content $LogFile -Tail 1500
        Set-Content -Path $LogFile -Value $tail
    }
}

function Test-App {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 8
        return ($r.StatusCode -eq 200)
    } catch { return $false }
}

function Test-Tunnel {
    return [bool](Get-CimInstance Win32_Process -Filter "Name='cloudflared.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match "run\s+$([regex]::Escape($Tunnel))(\s|$)" })
}

function Start-Piece {
    param([string]$Svc)
    if ($Controller) {
        Start-Process powershell.exe -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-File', $Controller, 'start', '-Service', $Svc -WindowStyle Hidden -Wait
    } elseif ($Svc -eq $AppService) {
        Start-Process $Python -ArgumentList '-u', '-m', 'gleaner', '--serve', '--port', $Port `
            -WorkingDirectory $Root -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $LogDir 'app.log') -RedirectStandardError (Join-Path $LogDir 'app.err.log')
    } else {
        Start-Process cloudflared -ArgumentList 'tunnel', '--config', $TunnelConfig, 'run', $Tunnel `
            -WorkingDirectory $Root -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $LogDir 'tunnel.log') -RedirectStandardError (Join-Path $LogDir 'tunnel.err.log')
    }
}

if ($Controller -and -not (Test-Path $Controller)) {
    Write-Log "controller not found at $Controller - nothing started"
    exit 1
}

Rotate-Log

# The tunnel is optional: without a config (and no controller owning it) it isn't watched.
$watchTunnel = [bool]$Controller -or (Test-Path $TunnelConfig)

$down = @()
if (-not (Test-App)) { $down += $AppService }
if ($watchTunnel -and -not (Test-Tunnel)) { $down += $TunnelService }

if (-not $down) {
    Write-Log 'all up'
} else {
    if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }
    foreach ($svc in $down) {
        Write-Log "$svc DOWN -> start"
        Start-Piece $svc
    }
    Start-Sleep -Seconds 20
    Write-Log ("post-start: app={0} tunnel={1}" -f (Test-App), $(if ($watchTunnel) { Test-Tunnel } else { 'n/a' }))
}
