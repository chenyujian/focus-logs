# Hidden launcher for the 15-min focus sync (replaces the deprecated VBScript wrapper).
# - Launched by Task Scheduler as: powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File run_hidden.ps1
# - Runs sync_focus_win.bat with a hidden console (no black window flashes while coding)
# - WAITS for the batch to finish and propagates its exit code, so Task Scheduler's
#   LastTaskResult reflects real failures instead of a fire-and-forget 0.

$ErrorActionPreference = 'Stop'
$bat = Join-Path $PSScriptRoot 'sync_focus_win.bat'

if (-not (Test-Path -LiteralPath $bat)) {
    Write-Error "Missing batch file: $bat"
    exit 2
}

try {
    $p = Start-Process -FilePath 'cmd.exe' `
                       -ArgumentList '/c', ('"' + $bat + '"') `
                       -WindowStyle Hidden -Wait -PassThru
    exit $p.ExitCode
} catch {
    exit 1
}
