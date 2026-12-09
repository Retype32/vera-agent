@echo off
rem Vera: one-time setup on Windows. Not yet tried on a Windows PC.
setlocal
cd /d "%~dp0"

where python >nul 2>nul || (echo Python 3.11 or newer is needed. & exit /b 1)

if not exist bin\vera-core.exe (
  where cargo >nul 2>nul || (echo The core is not built and Rust is not installed. Use the Windows bundle, or install Rust from rustup.rs. & exit /b 1)
  pushd core && cargo build --release && popd || exit /b 1
)
if not exist ui\dist\index.html (
  where npm >nul 2>nul || (echo The page is not built and Node is not installed. Use the Windows bundle, or install Node. & exit /b 1)
  pushd ui && call npm install && call npm run build && popd || exit /b 1
)

python -m venv agent\.venv || exit /b 1
agent\.venv\Scripts\python -m pip install --quiet -e agent || exit /b 1
echo.
echo Setup is done. Start Vera with run_vera.bat
