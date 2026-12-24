# Registers the "Rundown Gists" task: every morning at 5:30, Claude summarizes any saved or pasted
# link that still has no summary, and puts new videos under a topic (scripts\gist_write.py --saved --apply). Uses your Claude subscription through `claude -p`,
# and nothing at all when there is nothing new. Log: wl\gist-write.log.
# Remove it with: .\uninstall-tasks.ps1 -TaskName 'Rundown Gists'
param([string]$TaskName = 'Rundown Gists')
$ErrorActionPreference = 'Stop'

$repo = Split-Path (Split-Path $PSScriptRoot)
$parts = @((Join-Path $PSScriptRoot 'hidden_run.vbs'), (Join-Path $repo '.venv\Scripts\pythonw.exe'),
    (Join-Path $repo 'scripts\gist_write.py'), '--saved', '--apply')
$action = New-ScheduledTaskAction -Execute 'wscript.exe' `
    -Argument ('//B //Nologo ' + (($parts | ForEach-Object { "`"$_`"" }) -join ' '))
$trigger = New-ScheduledTaskTrigger -Daily -At '5:30 AM'
# Local time without a zone: with the UTC time it gets by default, the task shifts at each clock change.
$trigger.StartBoundary = (Get-Date).Date.AddHours(5.5).ToString('s')
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Host "Registered task: $TaskName (daily, 5:30 AM)"
