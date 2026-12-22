@echo off
rem The portable release is already set up. This script is only needed for a source checkout.
setlocal
cd /d "%~dp0"
if exist "runtime\python.exe" (
  echo The portable bundle is ready. Double-click run_vera.bat.
  exit /b 0
)
where python >nul 2>nul || (echo Python 3.11 or newer is required for a source checkout. & exit /b 1)
if not exist bin\vera-core.exe (
  where cargo >nul 2>nul || (echo Install Rust or download the portable Windows release. & exit /b 1)
  pushd core
  cargo build --release || exit /b 1
  popd
)
if not exist ui\dist\index.html (
  where npm >nul 2>nul || (echo Install Node or download the portable Windows release. & exit /b 1)
  pushd ui
  call npm ci || exit /b 1
  call npm run build || exit /b 1
  popd
)
python -m venv agent\.venv || exit /b 1
agent\.venv\Scripts\python -m pip install -e agent || exit /b 1
echo Setup is complete. Start Vera with run_vera.bat.
