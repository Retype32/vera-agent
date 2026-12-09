@echo off
rem Vera: start the page on this machine. Not yet tried on a Windows PC.
cd /d "%~dp0"
if not exist agent\.venv\Scripts\python.exe (echo Run setup.bat first. & exit /b 1)
start "" http://127.0.0.1:8756
agent\.venv\Scripts\python -m vera.cli serve %*
