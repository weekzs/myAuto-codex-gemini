@echo off
setlocal EnableExtensions
chcp 65001 >nul
title LingYi Notes - Build EXE

cd /d "%~dp0"

set "DEFAULT_VERSION=6.4.1"
set "APP_NAME=LingYiNotes"
set "APP_EXE=LingYiNotes.exe"
set "SPEC_FILE=build_exe.spec"
set "DIST_ROOT=dist"
set "BUILD_ROOT=build"
set "DIST_DIR=%DIST_ROOT%\%APP_NAME%"
set "CONDA_ENV_NAME=myAuto"

if /I "%~1"=="/?" goto help
if /I "%~1"=="-h" goto help
if /I "%~1"=="--help" goto help

if "%~1"=="" (
    set "APP_VERSION=%DEFAULT_VERSION%"
) else (
    set "APP_VERSION=%~1"
)

for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "BUILD_TS=%%I"
if not defined BUILD_TS (
    echo [ERROR] Failed to generate build timestamp.
    goto fail
)

set "ZIP_FILE=%DIST_ROOT%\%APP_NAME%_v%APP_VERSION%_%BUILD_TS%.zip"

echo =======================================================
echo  LingYi Notes v%APP_VERSION% - Build EXE
echo =======================================================
echo.
echo [INFO] Working directory : %CD%
echo [INFO] Spec file         : %SPEC_FILE%
echo [INFO] Output directory  : %DIST_DIR%
echo [INFO] Release zip       : %ZIP_FILE%
echo.
echo [CHECK] Current package assumptions:
echo   1. Entry point is main_pyqt.py
echo   2. GUI stack is PyQt6 only
echo   3. SVG/QSS assets live under src\gui_pyqt\styles
echo   4. ffmpeg.exe should exist in the project root for packaged builds
echo   5. tools\ is dev-only and must not be distributed
echo.

if not exist "main_pyqt.py" (
    echo [ERROR] main_pyqt.py not found. Run this script from the project root.
    goto fail
)

if not exist "%SPEC_FILE%" (
    echo [ERROR] %SPEC_FILE% not found.
    goto fail
)

where conda >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Conda is not available in PATH.
    echo         Run this script in Anaconda Prompt or make conda available first.
    goto fail
)

where powershell >nul 2>nul
if errorlevel 1 (
    echo [ERROR] PowerShell is not available in PATH.
    goto fail
)

echo [INFO] Activating conda environment: %CONDA_ENV_NAME%
call conda activate %CONDA_ENV_NAME% >nul 2>nul
if errorlevel 1 (
    for /f "delims=" %%I in ('conda info --base 2^>nul') do set "CONDA_BASE=%%I"
    if defined CONDA_BASE if exist "%CONDA_BASE%\condabin\conda.bat" (
        call "%CONDA_BASE%\condabin\conda.bat" activate %CONDA_ENV_NAME% >nul 2>nul
    )
)
if errorlevel 1 (
    echo [ERROR] Failed to activate conda environment: %CONDA_ENV_NAME%
    goto fail
)

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python is not available in the active environment.
    goto fail
)

where pyinstaller >nul 2>nul
if errorlevel 1 (
    echo [ERROR] PyInstaller is not available in the active environment.
    echo         Install it first: pip install pyinstaller
    goto fail
)

echo [INFO] Python executable:
python -c "import sys; print(sys.executable)"
if errorlevel 1 (
    echo [ERROR] Failed to inspect Python executable.
    goto fail
)

if not exist "ffmpeg.exe" (
    echo [WARN] ffmpeg.exe not found in project root.
    echo [WARN] Packaged app may fail to process video/audio until ffmpeg is provided.
    echo.
)

echo [INFO] Cleaning build outputs...
if exist "%BUILD_ROOT%" rmdir /s /q "%BUILD_ROOT%"
if exist "%DIST_DIR%" rmdir /s /q "%DIST_DIR%"
if not exist "%DIST_ROOT%" mkdir "%DIST_ROOT%"

echo [INFO] Building executable with PyInstaller...
pyinstaller "%SPEC_FILE%" --clean --noconfirm --distpath "%DIST_ROOT%" --workpath "%BUILD_ROOT%"
if errorlevel 1 (
    echo [ERROR] Build failed.
    goto fail
)

if not exist "%DIST_DIR%\%APP_EXE%" (
    echo [ERROR] Build output missing: %DIST_DIR%\%APP_EXE%
    goto fail
)

echo [INFO] Creating runtime directories...
if not exist "%DIST_DIR%\data" mkdir "%DIST_DIR%\data"
if not exist "%DIST_DIR%\data\audio" mkdir "%DIST_DIR%\data\audio"
if not exist "%DIST_DIR%\data\subtitles" mkdir "%DIST_DIR%\data\subtitles"
if not exist "%DIST_DIR%\data\summaries" mkdir "%DIST_DIR%\data\summaries"
if not exist "%DIST_DIR%\data\cache" mkdir "%DIST_DIR%\data\cache"
if not exist "%DIST_DIR%\data\asr_cache" mkdir "%DIST_DIR%\data\asr_cache"
if not exist "%DIST_DIR%\data\video" mkdir "%DIST_DIR%\data\video"
if not exist "%DIST_DIR%\data\images" mkdir "%DIST_DIR%\data\images"
if not exist "%DIST_DIR%\logs" mkdir "%DIST_DIR%\logs"

if exist "%ZIP_FILE%" del /f /q "%ZIP_FILE%" >nul 2>nul

echo [INFO] Creating release zip...
powershell -NoProfile -Command "Compress-Archive -Path '%DIST_DIR%' -DestinationPath '%ZIP_FILE%' -Force"
if errorlevel 1 (
    echo [ERROR] Failed to package zip.
    goto fail
)

if not exist "%ZIP_FILE%" (
    echo [ERROR] Zip package not found after packaging.
    goto fail
)

for %%I in ("%ZIP_FILE%") do set "ZIP_SIZE=%%~zI"
if not defined ZIP_SIZE set "ZIP_SIZE=unknown"

echo.
echo =======================================================
echo  Build completed successfully
echo.
echo  Version          : %APP_VERSION%
echo  Build timestamp  : %BUILD_TS%
echo  Output directory : %DIST_DIR%\
echo  Release zip      : %ZIP_FILE%
echo  Zip size         : %ZIP_SIZE% bytes
echo  Executable       : %DIST_DIR%\%APP_EXE%
echo.
echo  Distribution notes:
echo  1) Distribute the zip file, not the project root.
echo  2) Users should extract the entire folder before running.
echo  3) Keep ffmpeg.exe with the packaged app.
echo  4) Do not ship tools\, tests\, or source-only helper scripts.
echo =======================================================
echo.
pause
exit /b 0

:help
echo.
echo Build LingYi Notes Windows package.
echo.
echo Usage:
echo   build_exe.bat [version]
echo.
echo Examples:
echo   build_exe.bat
echo   build_exe.bat 6.4.1
echo.
echo Output:
echo   dist\LingYiNotes\
echo   dist\LingYiNotes_vVERSION_TIMESTAMP.zip
echo.
exit /b 0

:fail
echo.
echo Build aborted.
echo Press any key to exit...
pause >nul
exit /b 1
