@echo off
title Ollama Multi-User Rooms Hub
cd /d "%~dp0"

echo ========================================================
echo     Starting Ollama Multi-User Rooms ^& Context Hub
echo ========================================================
echo.

:: Ensure environment variables for Ollama network access
set OLLAMA_HOST=0.0.0.0:11434
set OLLAMA_ORIGINS=*

:: Check if Ollama is running
curl -s http://127.0.0.1:11434/api/version >nul 2>&1
if %errorlevel% neq 0 (
    echo [*] Starting Ollama in the background...
    start "" /B ollama serve
    timeout /t 3 /nobreak >nul
) else (
    echo [+] Ollama is already running!
)

:: Open browser
start "" powershell -Command "Start-Sleep -Seconds 2; Start-Process 'http://192.168.1.33:8080'"

:: Start FastAPI WebSocket Server
echo [*] Starting Rooms Web Server on port 8080...
echo.
python server.py

pause
