# Registers the auto-deploy watcher to start at Windows logon (current user, hidden window).
# Run once from the repo root:  powershell -ExecutionPolicy Bypass -File scripts\install_autodeploy.ps1
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\pythonw.exe"
$action = New-ScheduledTaskAction -Execute $py -Argument "`"$root\scripts\autodeploy.py`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "NarxAI autodeploy" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName "NarxAI autodeploy"
Write-Host "NarxAI autodeploy registered and started. Log: data\processed\autodeploy.log"
