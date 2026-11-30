@echo off
title ArticleAid Launcher
echo Starting ArticleAid Backend and Frontend...
start "ArticleAid Backend" "%~dp0start_backend.bat"
start "ArticleAid Frontend" "%~dp0start_frontend.bat"
echo ArticleAid services launched!
echo Backend:  http://localhost:8000 (Docs: http://localhost:8000/docs)
echo Frontend: http://localhost:5173
timeout /t 3 >nul
