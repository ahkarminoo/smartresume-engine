@echo off
set OLLAMA_MODELS=D:\Ai_resume_builder\ollama\models
set OLLAMA_HOST=127.0.0.1:11434
echo Starting Ollama server (models stored in D:\Ai_resume_builder\ollama\models)...
D:\Ai_resume_builder\ollama\ollama.exe serve
