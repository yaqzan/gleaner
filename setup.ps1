# One-time setup: creates .venv and installs dependencies.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = $null
$cmd = Get-Command python -ErrorAction SilentlyContinue
if ($cmd -and $cmd.Source -notlike "*WindowsApps*") {
    $python = @("python")
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $python = @("py", "-3")
} else {
    throw "Python 3.10+ not found on PATH."
}

if (-not (Test-Path .venv)) {
    & $python[0] $python[1..($python.Length)] -m venv .venv
}
& .venv\Scripts\python.exe -m pip install --upgrade pip
& .venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host ""
Write-Host "Done. Try:"
Write-Host "  .\rundown.cmd https://www.youtube.com/watch?v=..."
Write-Host "  .\rundown.cmd --serve    # web app at http://127.0.0.1:7778"
