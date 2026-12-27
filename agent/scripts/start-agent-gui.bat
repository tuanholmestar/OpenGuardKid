@echo off
setlocal
REM One-click launcher for OpenGuard Kids Guardy desktop app (Windows VM).
cd /d "%~dp0\..\.."

if exist "agent\venv\Scripts\pythonw.exe" (
    start "" "agent\venv\Scripts\pythonw.exe" -m agent.main --gui
    exit /b 0
)

if exist "agent\venv\Scripts\python.exe" (
    "agent\venv\Scripts\python.exe" -m agent.main --gui
    exit /b %ERRORLEVEL%
)

python -m agent.main --gui
exit /b %ERRORLEVEL%

