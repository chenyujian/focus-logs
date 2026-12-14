@echo off
rem ---------------------------------------------------------------------------
rem Focus logs sync: export ActivityWatch daily summary -> commit -> pull -> push
rem Every step is appended to logs\sync.log (git-ignored) with local timestamps,
rem so a failure can never be silent again. Non-zero exit code = failure.
rem ---------------------------------------------------------------------------
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "REPO=%%~fI"
cd /d "%REPO%"
if errorlevel 1 exit /b 1

if not exist "%REPO%\logs" mkdir "%REPO%\logs" >nul 2>&1
set "LOG=%REPO%\logs\sync.log"
set "OUTF=%TEMP%\focus_sync_%RANDOM%%RANDOM%.out"
set "TSF=%TEMP%\focus_sync_%RANDOM%%RANDOM%.ts"
set "AW_URL=http://127.0.0.1:5600"
set "GIT_TERMINAL_PROMPT=0"
set "GIT_ASKPASS="
rem keep python's stdout in UTF-8 so logs\sync.log stays single-encoding
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "RC=0"

call :ts
>>"%LOG%" echo [%TS%] ==== run start (repo=%REPO%) ====

rem ---------- 1) ActivityWatch self-heal (a crashed aw-qt used to stay dead) ----------
call :aw_check
if "%AW_OK%"=="1" goto :aw_done

call :ts
>>"%LOG%" echo [%TS%] WARN ActivityWatch API unreachable at %AW_URL%
set "AWROOT=%LOCALAPPDATA%\Programs\ActivityWatch"
if not exist "%AWROOT%\aw-server\aw-server.exe" goto :aw_dead
call :ts
>>"%LOG%" echo [%TS%] INFO self-heal: starting ActivityWatch modules (aw-qt tray cannot start on a locked session)
tasklist /fi "imagename eq aw-server.exe" 2>nul | find /i "aw-server.exe" >nul
if not errorlevel 1 (
  call :ts
  >>"%LOG%" echo [%TS%] WARN aw-server process running but API unreachable; killing hung/duplicate aw-server
  taskkill /f /im aw-server.exe >nul 2>&1
  call :sleep 3
)
tasklist /fi "imagename eq aw-qt.exe" 2>nul | find /i "aw-qt.exe" >nul
if not errorlevel 1 (
  call :ts
  >>"%LOG%" echo [%TS%] INFO aw-qt running; waiting 7s for aw-qt to auto-restart aw-server
  call :sleep 7
)
call :ensure_proc aw-server
call :sleep 8
call :ensure_proc aw-watcher-window
call :ensure_proc aw-watcher-afk

:aw_wait
set /a TRY=0
:aw_wait_loop
set /a TRY+=1
call :sleep 3
call :aw_check
if "%AW_OK%"=="1" goto :aw_recovered
if %TRY% LSS 8 goto :aw_wait_loop
goto :aw_dead

:aw_recovered
call :ts
>>"%LOG%" echo [%TS%] OK ActivityWatch recovered after %TRY% polls
goto :aw_done

:aw_dead
call :ts
>>"%LOG%" echo [%TS%] ERROR ActivityWatch still unreachable; skip export (no commit)
set "RC=1"
goto :finish

:aw_done

rem ---------- 2) export ----------
set "PY="
where python.exe >nul 2>&1
if not errorlevel 1 set "PY=python"
if defined PY goto :have_py
where py.exe >nul 2>&1
if not errorlevel 1 set "PY=py -3"
:have_py
if not defined PY goto :no_py

call :ts
%PY% "scripts\export_daily_focus.py" >"%OUTF%" 2>&1
set "PYRC=%ERRORLEVEL%"
>>"%LOG%" echo [%TS%] export exit=%PYRC%
if exist "%OUTF%" type "%OUTF%" >>"%LOG%"
if not "%PYRC%"=="0" goto :export_failed

set "LATEST_TXT=missing"
for /f "usebackq delims=" %%I in (`powershell -NoProfile -NonInteractive -Command "if (Test-Path 'LATEST.md') { (Get-Item 'LATEST.md').LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss') }"`) do set "LATEST_TXT=%%I"
call :ts
>>"%LOG%" echo [%TS%] LATEST.md mtime=%LATEST_TXT%
goto :git_commit

:no_py
call :ts
>>"%LOG%" echo [%TS%] ERROR python / py launcher not found in PATH
set "RC=1"
goto :finish

:export_failed
call :ts
>>"%LOG%" echo [%TS%] ERROR export failed (exit=%PYRC%); nothing to commit
set "RC=1"
goto :finish

rem ---------- 3) commit / pull / push ----------
:git_commit
git add reports LATEST.md >"%OUTF%" 2>&1
git diff --cached --quiet
if not errorlevel 1 goto :no_change

call :ts
set "MSG=focus(win): %TS%"
git commit -m "%MSG%" >"%OUTF%" 2>&1
set "CMRC=%ERRORLEVEL%"
>>"%LOG%" echo [%TS%] commit "%MSG%" exit=%CMRC%
if exist "%OUTF%" type "%OUTF%" >>"%LOG%"
if not "%CMRC%"=="0" goto :commit_failed
goto :git_pull

:commit_failed
call :ts
>>"%LOG%" echo [%TS%] ERROR git commit failed
set "RC=1"
goto :finish

:no_change
call :ts
>>"%LOG%" echo [%TS%] INFO export produced no diff (stats unchanged); nothing to commit

:git_pull
call :find_proxy
call :ts
if defined PROXY (>>"%LOG%" echo [%TS%] local proxy detected: %PROXY%) else (>>"%LOG%" echo [%TS%] no local proxy detected, using direct connection)

call :gitnet pull --rebase --autostash origin main
set "PLRC=%ERRORLEVEL%"
if not "%PLRC%"=="0" goto :pull_failed

call :gitnet push origin main
set "PHRC=%ERRORLEVEL%"
if not "%PHRC%"=="0" goto :push_failed

set "HEAD_SHA="
set "ORIG_SHA="
for /f %%I in ('git rev-parse HEAD 2^>nul') do set "HEAD_SHA=%%I"
for /f %%I in ('git rev-parse origin/main 2^>nul') do set "ORIG_SHA=%%I"
call :ts
if /i "%HEAD_SHA%"=="%ORIG_SHA%" (
  >>"%LOG%" echo [%TS%] OK synced HEAD=origin=%HEAD_SHA%
) else (
  >>"%LOG%" echo [%TS%] ERROR sha mismatch HEAD=%HEAD_SHA% origin=%ORIG_SHA%
  set "RC=1"
)
goto :finish

:pull_failed
call :ts
>>"%LOG%" echo [%TS%] ERROR pull failed (network/proxy/conflict); leaving local commits for next run
set "RC=1"
goto :finish

:push_failed
call :ts
>>"%LOG%" echo [%TS%] ERROR push failed (network/auth/credentials); commits kept locally
set "RC=1"
goto :finish

:finish
call :ts
>>"%LOG%" echo [%TS%] ==== run end rc=%RC% ====
del /q "%OUTF%" >nul 2>&1
del /q "%TSF%" >nul 2>&1
exit /b %RC%

rem ---------- helpers ----------
rem Start an ActivityWatch module unless it is already running (hidden, detached).
:ensure_proc
tasklist /fi "imagename eq %~1.exe" 2>nul | find /i "%~1.exe" >nul
if not errorlevel 1 (
  call :ts
  >>"%LOG%" echo [%TS%] INFO %~1 already running
  exit /b 0
)
powershell -NoProfile -NonInteractive -Command "Start-Process -FilePath '%AWROOT%\%~1\%~1.exe' -WindowStyle Hidden" >nul 2>&1
call :ts
>>"%LOG%" echo [%TS%] INFO started %~1
exit /b 0

rem Run a network git command: try the local proxy first (github.com is often
rem unreachable directly on this network), then fall back to a direct connection.
rem Logs both attempts; returns the exit code of the attempt that succeeded.
:gitnet
set "NRC=1"
if not defined PROXY goto :gitnet_direct
call :ts
git -c http.proxy=%PROXY% %* >"%OUTF%" 2>&1
set "NRC=%ERRORLEVEL%"
>>"%LOG%" echo [%TS%] git %* via proxy %PROXY% exit=%NRC%
if exist "%OUTF%" type "%OUTF%" >>"%LOG%"
if "%NRC%"=="0" exit /b 0
:gitnet_direct
call :ts
git %* >"%OUTF%" 2>&1
set "NRC=%ERRORLEVEL%"
>>"%LOG%" echo [%TS%] git %* direct exit=%NRC%
if exist "%OUTF%" type "%OUTF%" >>"%LOG%"
exit /b %NRC%

rem Detect a local HTTP/SOCKS proxy port (Clash Verge etc.) and store host:port in PROXY.
:find_proxy
set "PROXY="
for %%P in (1087 7890 7897 7891 10809 1080) do (
  if not defined PROXY (
    powershell -NoProfile -NonInteractive -Command "try { $c = New-Object System.Net.Sockets.TcpClient; $c.Connect('127.0.0.1', %%P); $c.Close(); exit 0 } catch { exit 1 }" >nul 2>&1
    if not errorlevel 1 set "PROXY=127.0.0.1:%%P"
  )
)
exit /b 0

:ts
powershell -NoProfile -NonInteractive -Command "'{0:yyyy-MM-dd HH:mm:ss}' -f (Get-Date)" >"%TSF%" 2>nul
set /p TS=<"%TSF%"
if not defined TS set "TS=unknown"
exit /b 0

:aw_check
set "AW_OK=0"
if not exist "%SystemRoot%\System32\curl.exe" goto :aw_check_end
"%SystemRoot%\System32\curl.exe" -s -o NUL --max-time 4 "%AW_URL%/api/0/info" >nul 2>&1
if errorlevel 1 goto :aw_check_end
set "AW_OK=1"
:aw_check_end
exit /b 0

:sleep
ping -n %1 127.0.0.1 >nul 2>&1
exit /b 0
