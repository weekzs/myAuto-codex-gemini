@echo off
title License Generator - Developer Tool

echo ========================================
echo License Generator - Starting...
echo ========================================
echo.

cd /d "%~dp0\.."

REM Activate conda environment and run
call conda activate myAuto 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [WARN] Conda environment 'myAuto' not found, using system Python...
    python tools/license_generator_gui.py
) else (
    echo [OK] Conda environment 'myAuto' activated
    python tools/license_generator_gui.py
)

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Tool failed to start
    echo Please make sure dependencies are installed: pip install -r requirements.txt
    echo.
    pause
)
