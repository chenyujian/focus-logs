@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0\.."

where python >nul 2>&1
if %errorlevel%==0 (
  python scripts\export_daily_focus.py
) else (
  py -3 scripts\export_daily_focus.py
)

git add reports/ LATEST.md >nul 2>&1
git diff --cached --quiet
if %errorlevel%==0 (
  exit /b 0
)

for /f "tokens=1-3 delims=/ " %%a in ('date /t') do set D=%%a-%%b-%%c
for /f "tokens=1-2 delims=: " %%a in ('time /t') do set T=%%a:%%b
git commit -m "focus(win): %D% %T%" >nul 2>&1
git pull --rebase --autostash origin main >nul 2>&1
git push origin main >nul 2>&1
exit /b 0
