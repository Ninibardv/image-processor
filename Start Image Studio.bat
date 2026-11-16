@echo off
rem Double-click in Explorer to start Image Studio
setlocal

cd /d "%~dp0frontend" || goto fail

rem In case PATH wasn't refreshed after installing uv
set "PATH=%USERPROFILE%\.local\bin;%PATH%"

where node >nul 2>nul || (
  echo Node.js is not installed: https://nodejs.org
  goto fail
)

where uv >nul 2>nul || (
  echo uv is not installed: https://docs.astral.sh/uv/getting-started/installation/
  goto fail
)

rem First start, Real-ESRGAN or the background model still missing, or new
rem packages since the last run: install what's needed
if not exist node_modules goto setup
if not exist ..\backend\.venv goto setup
if not exist ..\backend\tools\realesrgan goto setup
if not exist ..\backend\tools\background\isnet-general-use.onnx goto setup
node -e "const f=require('fs');process.exit(f.statSync('package-lock.json').mtimeMs>f.statSync('node_modules/.package-lock.json').mtimeMs?1:0)" || goto setup
goto run

:setup
call npm run setup || (
  echo Setup failed, see the messages above.
  goto fail
)

:run
call npm run dev || goto fail
exit /b 0

:fail
echo.
pause
exit /b 1
