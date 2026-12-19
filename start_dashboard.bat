@echo off
cd /d "%~dp0"
echo Starting PTE Core Crawler & Admin Dashboard on http://127.0.0.1:8000 ...
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
pause
