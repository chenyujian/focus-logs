# Register the per-user scheduled task that keeps focus-logs in sync (no Admin required).
#
# Design notes (this replaces the old VBScript-wrapper version, which depended on
# wscript.exe + run_silent.vbs - VBScript is deprecated on Windows 11 25H2 and the
# fire-and-forget wrapper made every failure invisible):
#   * action      : powershell -File scripts\run_hidden.ps1  (hidden console, waits,
#                   propagates the batch exit code so Task Scheduler reports real failures)
#   * triggers    : repeating 15-min TimeTrigger aligned to :00/:15/:30/:45, endless,
#                   PLUS an AtLogOn trigger so a reboot/logon syncs immediately
#   * StartWhenAvailable  -> a run missed while asleep/offline is executed as soon as possible
#   * AllowStartIfOnBatteries / DontStopIfGoingOnBatteries -> battery or AC<->battery
#                   switches never skip or kill the run
#   * ExecutionTimeLimit  -> a hung git/network run is killed after 10 min instead of
#                   silently blocking every later trigger (old task had no limit)
#   * MultipleInstances   : IgnoreNew, so overlapping runs can never fight over .git

$ErrorActionPreference = "Stop"

$RepoDir  = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Launcher = Join-Path $RepoDir "scripts\run_hidden.ps1"
$BatPath  = Join-Path $RepoDir "scripts\sync_focus_win.bat"
$TaskName = "FocusReportSync"
$Me       = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

foreach ($f in @($Launcher, $BatPath)) {
  if (-not (Test-Path -LiteralPath $f)) { throw "Missing script: $f" }
}

$Action = New-ScheduledTaskAction `
  -Execute "powershell.exe" `
  -Argument ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $Launcher + '"')

# First repetition aligned to the next quarter hour, then every 15 minutes, endlessly.
$now  = Get-Date
$next = $now.Date.AddHours($now.Hour).AddMinutes(([math]::Floor($now.Minute / 15) + 1) * 15)
$TriggerRepeat = New-ScheduledTaskTrigger -Once -At $next `
  -RepetitionInterval (New-TimeSpan -Minutes 15) `
  -RepetitionDuration ([TimeSpan]::FromDays(3650))
$TriggerLogon = New-ScheduledTaskTrigger -AtLogOn -User $Me

$Settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 10) `
  -MultipleInstances IgnoreNew `
  -RestartCount 3 `
  -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask `
  -TaskName $TaskName `
  -Action $Action `
  -Trigger @($TriggerRepeat, $TriggerLogon) `
  -Settings $Settings `
  -User $Me `
  -RunLevel Limited `
  -Description "ActivityWatch daily screen-time summary -> focus-logs private repo (every 15 min, battery-safe, self-healing)." `
  -Force | Out-Null

Write-Host "OK: '$TaskName' registered for $Me"
Write-Host "  action : powershell -File `"$Launcher`""
Write-Host "  next   : $next  (then every 15 min)"
Write-Host "  verify : Get-ScheduledTask -TaskName $TaskName | Get-ScheduledTaskInfo"
Write-Host "  remove : Unregister-ScheduledTask -TaskName $TaskName -Confirm:`$false"
