# Removes the watchdog scheduled task. Pass -TaskName for a task registered
# under another name.
param([string]$TaskName = 'Rundown Watchdog')
$ErrorActionPreference = 'SilentlyContinue'
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
if (-not $?) { schtasks /delete /tn "$TaskName" /f | Out-Null }
Write-Host "Removed task: $TaskName"
