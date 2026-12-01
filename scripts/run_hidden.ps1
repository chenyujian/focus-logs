# LEGACY / MANUAL-ONLY launcher for the 15-min focus sync.
#
# SUPERSEDED BY run_hidden.vbs. Do NOT point the scheduled task back at this file.
# Task Scheduler launches the action with "run only when user is logged on", i.e. in
# the interactive session, and this machine's default terminal is Windows Terminal,
# which ignores "-WindowStyle Hidden". The task therefore flashed a visible terminal
# window on the desktop for the whole 15-18 s sync, every 15 minutes. The current
# action is:  wscript.exe //nologo scripts\run_hidden.vbs
#
# Kept only so the sync can be run by hand for debugging:
#   powershell -NoProfile -ExecutionPolicy Bypass -File run_hidden.ps1
# It runs sync_focus_win.bat with a hidden console, waits for it, and propagates its
# exit code so failures are not silent.

$ErrorActionPreference = 'Stop'
$bat = Join-Path $PSScriptRoot 'sync_focus_win.bat'

if (-not (Test-Path -LiteralPath $bat)) {
    Write-Error "Missing batch file: $bat"
    exit 2
}

try {
    $p = Start-Process -FilePath 'cmd.exe' `
                       -ArgumentList '/c', ('"' + $bat + '"') `
                       -WindowStyle Hidden -PassThru
    # WaitForExit() waits for cmd.exe ONLY. Do NOT use Start-Process -Wait here:
    # it also waits for descendants, and the batch may launch ActivityWatch modules,
    # which would keep this wrapper (and therefore the task instance) alive forever.
    # A never-ending instance + MultipleInstancesPolicy=IgnoreNew silently blocks
    # every later 15-min trigger (this is the 0x800710E0 failure mode).
    $p.WaitForExit()
    exit $p.ExitCode
} catch {
    exit 1
}
