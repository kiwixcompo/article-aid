@echo off
title ArticleAid Backend
cd /d "%~dp0\backend"
echo ===================================================
echo   ArticleAid Backend API
echo   URL: http://localhost:8000
echo   Docs: http://localhost:8000/docs
echo ===================================================

if exist "C:\Users\Admin\AppData\Local\Programs\Python\Python312\python.exe" (
    "C:\Users\Admin\AppData\Local\Programs\Python\Python312\python.exe" -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
    goto end
)

where py >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    py -3.12 -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
    goto end
)

python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload

:end
pause
