@echo off
title SmartResume Engine
cd /d D:\Ai_resume_builder
echo.
echo  ============================================
echo   SmartResume Engine - Starting up...
echo  ============================================
echo.

REM ── Start Ollama server in a background window ──────────
echo  [1/2] Starting Ollama server...
start "Ollama Server" cmd /k "set OLLAMA_MODELS=D:\Ai_resume_builder\ollama\models && set OLLAMA_HOST=127.0.0.1:11434 && D:\Ai_resume_builder\ollama\ollama.exe serve"

REM ── Give Ollama a moment to bind the port ───────────────
timeout /t 3 /nobreak >nul

REM ── Start FastAPI server ─────────────────────────────────
echo  [2/2] Starting web server...
echo.
echo  Open your browser at:  http://localhost:8000
echo.
start "" "http://localhost:8000"

D:\Ai_resume_builder\.venv\Scripts\uvicorn.exe server:app --host 127.0.0.1 --port 8000
