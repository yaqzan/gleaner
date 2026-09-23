# Removes the watchdog scheduled task. Pass -TaskName for a task registered
# under another name.
param([string]$TaskName = 'Gleaner Watchdog')
$ErrorActionPreference = 'SilentlyContinue'
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
if (-not $?) { schtasks /delete /tn "$TaskName" /f | Out-Null }
Write-Host "Removed task: $TaskName"
