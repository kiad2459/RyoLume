@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0.deps"
set "PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%PY%" goto run
where py.exe >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0app.py"
  exit /b
)
where python.exe >nul 2>&1
if not errorlevel 1 (
  python "%~dp0app.py"
  exit /b
)
echo Python 3.11+ with Tkinter is required.
pause
exit /b 1
:run
"%PY%" "%~dp0app.py"

