@echo off
rem Start the portable release or a developer source checkout on loopback.
setlocal
cd /d "%~dp0"
if exist "runtime\python.exe" (
  "runtime\python.exe" -m vera.launcher %*
) else if exist "agent\.venv\Scripts\python.exe" (
  "agent\.venv\Scripts\python.exe" -m vera.launcher %*
) else (
  echo Vera is not set up. Extract the full portable ZIP or run setup.bat in a source checkout.
  pause
  exit /b 1
)
set "VERA_EXIT=%ERRORLEVEL%"
if not "%VERA_EXIT%"=="0" (
  echo.
  echo Vera could not start. If port 8756 is busy, try run_vera.bat --port 8757.
  pause
)
exit /b %VERA_EXIT%
