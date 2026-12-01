# Register the per-user scheduled task that keeps focus-logs in sync (no Admin required).
#
# Design notes:
#   * action      : wscript.exe scripts\run_hidden.vbs  (NO console window, waits,
#                   propagates the batch exit code so Task Scheduler reports real failures)
#   * triggers    : repeating 15-min TimeTrigger aligned to :00/:15/:30/:45, endless,
#                   PLUS an AtLogOn trigger so a reboot/logon syncs immediately
#   * StartWhenAvailable  -> a run missed while asleep/offline is executed as soon as possible
#   * AllowStartIfOnBatteries / DontStopIfGoingOnBatteries -> battery or AC<->battery
#                   switches never skip or kill the run
#   * ExecutionTimeLimit  -> a hung git/network run is killed after 10 min instead of
#                   silently blocking every later trigger (old task had no limit)
#   * MultipleInstances   : IgnoreNew, so overlapping runs can never fight over .git
#
# WHY wscript.exe AND NOT powershell.exe (this is the fix for the "CMD window pops
# up every 15 minutes" bug):
#   The previous version ran
#       powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass
#                      -WindowStyle Hidden -File scripts\run_hidden.ps1
#   whether the user is logged on, so it starts in the interactive session. On this
#   machine the default terminal application is Windows Terminal
#   (window class CASCADIA_HOSTING_WINDOW_CLASS), and "-WindowStyle Hidden" only
#   hides a classic conhost window: Windows Terminal ignores it. Result: a visible
#   terminal window appeared on the desktop for the whole 15-18 s sync, 4x/hour.
#   Measured: powershell -WindowStyle Hidden -> visible window; wscript + VBS
#   Run(cmd,0,True) -> no visible window. Do not change this back.
#
#   VBScript itself is on Microsoft's deprecation path, but wscript.exe + the
#   VBScript engine are still shipped and working as of Windows 11 25H2
#   (build 26200). If a future Windows drops them, replace run_hidden.vbs with a
#   tiny Windows-subsystem .exe launcher (CreateProcess + CREATE_NO_WINDOW) -- the
#   requirement is only "do not create a console window", not "use VBScript".

$ErrorActionPreference = "Stop"

$RepoDir  = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Launcher = Join-Path $RepoDir "scripts\run_hidden.vbs"
$BatPath  = Join-Path $RepoDir "scripts\sync_focus_win.bat"
$TaskName = "FocusReportSync"
$Me       = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

foreach ($f in @($Launcher, $BatPath)) {
  if (-not (Test-Path -LiteralPath $f)) { throw "Missing script: $f" }
}

$Action = New-ScheduledTaskAction `
  -Execute "wscript.exe" `
  -Argument ('//nologo "' + $Launcher + '"')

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
Write-Host "  action : wscript.exe //nologo `"$Launcher`""
Write-Host "  next   : $next  (then every 15 min)"
Write-Host "  verify : Get-ScheduledTask -TaskName $TaskName | Get-ScheduledTaskInfo"
Write-Host "  remove : Unregister-ScheduledTask -TaskName $TaskName -Confirm:`$false"
