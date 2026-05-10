@echo off
setlocal EnableExtensions
chcp 65001 >nul
title LingYi Notes - Cloudflare Deploy

cd /d "%~dp0\..\.."

echo ========================================
echo LingYi Notes - Cloudflare Deploy Helper
echo ========================================
echo.
echo This helper runs the recommended Cloudflare deployment steps.
echo Please configure deploy\cloudflare\account-worker\wrangler.toml first.
echo Secrets are set with:
echo   wrangler secret put LINGYI_CODE_HASH_PEPPER
echo   wrangler secret put SESSION_SECRET
echo.

where npm >nul 2>nul
if errorlevel 1 (
    echo [ERROR] npm was not found. Please install Node.js 20+ first.
    pause
    exit /b 1
)

where wrangler >nul 2>nul
if errorlevel 1 (
    echo [INFO] wrangler was not found globally. Project-local wrangler will be installed by npm install.
)

echo [1/5] Installing Worker dependencies...
cd /d "%~dp0account-worker"
call npm install
if errorlevel 1 goto error

echo [2/5] Type checking Worker...
call npm run typecheck
if errorlevel 1 goto error

echo [3/5] Applying D1 migrations...
call npm run d1:migrate
if errorlevel 1 goto error

echo [4/5] Deploying Worker...
call npm run deploy
if errorlevel 1 goto error

echo [5/5] Deploying Pages admin...
cd /d "%~dp0admin-pages"
call npm install
if errorlevel 1 goto error
call npm run deploy
if errorlevel 1 goto error

echo.
echo [OK] Cloudflare deploy commands finished.
echo Admin: https://weekzs.xyz/admin
pause
exit /b 0

:error
echo.
echo [ERROR] Cloudflare deployment failed. Check the log above.
pause
exit /b 1
