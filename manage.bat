@echo off
setlocal EnableExtensions
title LingYi Notes - Manager

cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

echo ========================================
echo LingYi Notes - Manager
echo ========================================
echo.

set "PYTHON_CMD="

if exist "D:\AppInstall\anconda\envs\myAuto\python.exe" (
    set "PYTHON_CMD=D:\AppInstall\anconda\envs\myAuto\python.exe"
)

if not defined PYTHON_CMD if exist "%USERPROFILE%\.conda\envs\myAuto\python.exe" (
    set "PYTHON_CMD=%USERPROFILE%\.conda\envs\myAuto\python.exe"
)

if not defined PYTHON_CMD if exist "%CONDA_PREFIX%\python.exe" (
    set "PYTHON_CMD=%CONDA_PREFIX%\python.exe"
)

if not defined PYTHON_CMD (
    call conda activate myAuto 2>nul
    if errorlevel 1 (
        echo [WARN] Conda environment myAuto was not activated. Using current Python.
    ) else (
        echo [OK] Conda environment myAuto activated.
    )
    set "PYTHON_CMD=python"
) else (
    echo [OK] Using Python: %PYTHON_CMD%
)

"%PYTHON_CMD%" -c "import PyQt6" 2>nul
if errorlevel 1 (
    echo.
    echo [ERROR] PyQt6 is not installed in the selected Python environment.
    echo Python: %PYTHON_CMD%
    echo.
    echo Please install dependencies in myAuto:
    echo   conda activate myAuto
    echo   pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

"%PYTHON_CMD%" tools\lingyi_manager.py
if errorlevel 1 (
    echo.
    echo [ERROR] Manager failed to start.
    echo Python: %PYTHON_CMD%
    echo.
    pause
    exit /b 1
)

exit /b 0
