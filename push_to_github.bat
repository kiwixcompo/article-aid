@echo off
setlocal enabledelayedexpansion
title ArticleAid - Push to GitHub (Auto-Deploy to Cloudflare)
cd /d "%~dp0"

echo ============================================================
echo   ArticleAid -> GitHub Auto-Push (Triggers Cloudflare Build)
echo ============================================================
echo.

where git >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Git is not installed or not in PATH.
    echo Download Git from: https://git-scm.com/downloads
    pause
    exit /b 1
)

if not exist ".git" (
    echo [INFO] Initializing new Git repository...
    git init
    git branch -M main
)

set DEFAULT_REPO_URL=https://github.com/kiwixcompo/article-aid.git

git remote get-url origin >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [INFO] Configuring GitHub 'origin' remote: %DEFAULT_REPO_URL%
    git remote add origin "%DEFAULT_REPO_URL%"
) else (
    git remote set-url origin "%DEFAULT_REPO_URL%"
)

for /f "delims=" %%b in ('git rev-parse --abbrev-ref HEAD 2^>nul') do set BRANCH=%%b
if "%BRANCH%"=="" set BRANCH=main

echo.
echo [1/4] Staging all changes...
git add -A

git status -s
echo.

for /f "tokens=1-3 delims=/ " %%a in ('date /t') do set TODAY=%%c-%%a-%%b
for /f "tokens=1-2 delims=: " %%a in ('time /t') do set NOW=%%a:%%b

set /p COMMIT_MSG="Enter commit message (press Enter for default): "
if "!COMMIT_MSG!"=="" set COMMIT_MSG=Update ArticleAid (%TODAY% %NOW%)

echo.
echo [2/4] Committing changes...
git diff --cached --quiet
if %ERRORLEVEL% EQU 0 (
    echo [INFO] No new file changes to commit. Pushing existing commits...
) else (
    git commit -m "!COMMIT_MSG!"
    if !ERRORLEVEL! NEQ 0 (
        echo [ERROR] Git commit failed. If this is your first commit, set your Git identity:
        echo   git config --global user.name "Your Name"
        echo   git config --global user.email "you@example.com"
        pause
        exit /b 1
    )
)

echo.
echo [3/4] Pushing to GitHub (origin/%BRANCH%)...
git push -u origin %BRANCH%
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [WARN] Push failed. If remote has newer commits, try:
    echo   git pull --rebase origin %BRANCH%
    echo   and run this script again.
    pause
    exit /b 1
)

echo.
echo [4/4] Done! GitHub updated.
echo Cloudflare Pages will automatically detect the push and deploy the new version.
echo.
pause
