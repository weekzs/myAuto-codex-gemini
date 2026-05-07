@echo off
chcp 65001 >nul 2>&1
title LingYi Notes - PyQt6 Launcher

REM ============================================================
REM  LingYi Notes - PyQt6 Version Launcher
REM  Activates the conda environment and runs the application.
REM ============================================================

echo.
echo  ========================================
echo    LingYi Notes - PyQt6 Version
echo    Starting application ...
echo  ========================================
echo.

REM --- Detect conda installation path ---
set "CONDA_BASE=D:\AppInstall\anconda"

if not exist "%CONDA_BASE%\Scripts\activate.bat" (
    echo [ERROR] Conda not found at %CONDA_BASE%
    echo         Please update CONDA_BASE in this script.
    pause
    exit /b 1
)

REM --- Activate conda environment ---
echo [INFO] Activating conda environment: myAuto ...
call "%CONDA_BASE%\Scripts\activate.bat" myAuto

if errorlevel 1 (
    echo [ERROR] Failed to activate conda environment "myAuto".
    echo         Please ensure the environment exists:
    echo         conda create -n myAuto python=3.11
    pause
    exit /b 1
)

echo [INFO] Conda environment activated successfully.

REM --- Change to project directory ---
cd /d "%~dp0"
echo [INFO] Working directory: %cd%

REM --- Check Python availability ---
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found in the active environment.
    pause
    exit /b 1
)

REM --- Check PyQt6 dependency ---
python -c "from PyQt6.QtWidgets import QApplication" >nul 2>&1
if errorlevel 1 (
    echo [WARNING] PyQt6 not installed. Installing now ...
    pip install PyQt6 -q
)

REM --- Check OpenAI dependency ---
python -c "import openai" >nul 2>&1
if errorlevel 1 (
    echo [WARNING] OpenAI package not installed. Installing now ...
    pip install openai -q
)

REM --- Launch application ---
echo [INFO] Launching LingYi Notes (PyQt6) ...
echo.

REM Ensure UTF-8 encoding for Python
set PYTHONUTF8=1

python main_pyqt.py

if errorlevel 1 (
    echo.
    echo [ERROR] Application exited with an error.
    pause
    exit /b 1
)

echo.
echo [INFO] Application closed normally.
exit /b 0