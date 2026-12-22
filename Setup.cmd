@echo off
setlocal
cd /d "%~dp0"
set "PYCMD="
py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 set "PYCMD=py -3.12"
if not defined PYCMD (
  python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYCMD=python"
)
if not defined PYCMD (
  echo Python 3.12 or newer is required. Install it from https://www.python.org/downloads/ and retry.
  pause
  exit /b 1
)
%PYCMD% -m pip install --target "%~dp0.deps" -r "%~dp0requirements.txt"
if errorlevel 1 (
  echo Setup failed. See messages above.
  pause
  exit /b 1
)
echo Setup completed. Run bootstrap.pyw with Python (or pythonw.exe for no console).
pause
