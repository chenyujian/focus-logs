# Register a transparent per-user scheduled task (no Admin required)
# Runs every 15 minutes after logon to export ActivityWatch summary and push to focus-logs.

$ErrorActionPreference = "Stop"
$RepoDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BatPath = Join-Path $RepoDir "scripts\sync_focus_win.bat"
$TaskName = "FocusReportSync"

if (-not (Test-Path $BatPath)) {
  throw "Missing script: $BatPath"
}

$Action = New-ScheduledTaskAction `
  -Execute "wscript.exe" `
  -Argument "//B //Nologo `"$RepoDir\scripts\run_silent.vbs`" `"$BatPath`""

# Create tiny VBScript wrapper so the 15-min sync never flashes a black cmd window during coding
$VbsPath = Join-Path $RepoDir "scripts\run_silent.vbs"
$VbsContent = 'CreateObject("WScript.Shell").Run Chr(34) & WScript.Arguments(0) & Chr(34), 0, False'
Set-Content -Path $VbsPath -Value $VbsContent -Encoding ASCII

$TriggerLogon = New-ScheduledTaskTrigger -AtLogOn
$TriggerRepeat = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15) -RepetitionDuration (New-TimeSpan -Days 3650)

$Settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 5)

Register-ScheduledTask `
  -TaskName $TaskName `
  -Action $Action `
  -Trigger @($TriggerLogon, $TriggerRepeat) `
  -Settings $Settings `
  -Description "Transparent ActivityWatch daily screen-time summary sync to private focus-logs repo." `
  -Force | Out-Null

Write-Host "✅ Scheduled task '$TaskName' registered (every 15 min, current user)."
Write-Host "   Verify: Get-ScheduledTask -TaskName $TaskName"
Write-Host "   Remove: Unregister-ScheduledTask -TaskName $TaskName -Confirm:`$false"
