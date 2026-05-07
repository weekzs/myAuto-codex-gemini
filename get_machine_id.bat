@echo off
title Get Machine ID

echo ========================================
echo Generating Machine ID...
echo ========================================
echo.

cd /d "%~dp0"

REM Activate conda environment and run
call conda activate myAuto 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [WARN] Conda environment 'myAuto' not found, using system Python...
) else (
    echo [OK] Conda environment 'myAuto' activated
)

REM Execute python command to get machine ID
python -c "from src.utils.machine_id import get_machine_id; print(get_machine_id())" > machine_id.txt

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Failed to generate Machine ID
    echo Please make sure dependencies are installed.
    echo.
    pause
    exit /b 1
)

echo.
echo [SUCCESS] Machine ID has been saved to machine_id.txt
echo.
echo Your Machine ID is:
type machine_id.txt
echo.
echo Please send this file or ID to the developer to get your license code.
echo.
pause
