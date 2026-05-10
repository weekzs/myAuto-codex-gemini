@echo off
setlocal EnableExtensions
title LingYi Notes - Manager

cd /d "%~dp0"

echo ========================================
echo LingYi Notes - Manager
echo ========================================
echo.

call conda activate myAuto 2>nul
if errorlevel 1 (
    echo [INFO] Conda environment myAuto was not activated. Using current Python.
) else (
    echo [OK] Conda environment myAuto activated.
)

set PYTHONUTF8=1
python tools\lingyi_manager.py
if errorlevel 1 (
    echo.
    echo [ERROR] Manager failed to start.
    echo Make sure PyQt6 is installed in the active Python environment.
    echo.
    pause
    exit /b 1
)

exit /b 0
