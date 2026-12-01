' Silent launcher for the 15-min focus sync.
'
' WHY THIS FILE EXISTS
' The task used to run:
'     powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass
'                    -WindowStyle Hidden -File run_hidden.ps1
' On this machine the default terminal application is Windows Terminal
' (CASCADIA_HOSTING_WINDOW_CLASS). "-WindowStyle Hidden" only hides a classic
' conhost window; Windows Terminal ignores it, so a visible terminal window
' popped up on the desktop every 15 minutes for the whole 15-18 s sync.
'
' wscript.exe is a GUI-subsystem host: it never creates a console window, and
' Run(..., 0, True) passes SW_HIDE at process creation (which IS honoured) and
' waits for the batch to finish, so Task Scheduler's LastTaskResult still
' reports the real exit code instead of a fire-and-forget 0.

Option Explicit

Dim sh, fso, bat, rc

Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

bat = "C:\Users\cheny\focus-logs\scripts\sync_focus_win.bat"

If Not fso.FileExists(bat) Then
    ' Exit code 2 shows up as LastTaskResult in Task Scheduler; no window is
    ' opened, and no MsgBox is used, so nothing can block an unattended run.
    WScript.Quit 2
End If

rc = sh.Run("cmd.exe /d /c """ & bat & """", 0, True)
WScript.Quit rc
