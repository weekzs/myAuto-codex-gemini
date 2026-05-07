@echo off
setlocal
chcp 65001 >nul
title Auto Package Release

set "APP_NAME=myAuto"
set "VERSION=6.0.0"
set "DIST_DIR=dist\%APP_NAME%_v%VERSION%"
set "ZIP_FILE=dist\%APP_NAME%_v%VERSION%.zip"

echo =======================================================
echo  Building release package: %APP_NAME% v%VERSION%
echo =======================================================
echo.

REM 1. Clean old build files
if exist "dist" (
    echo [INFO] Cleaning old dist directory...
    rmdir /s /q "dist"
)
mkdir "%DIST_DIR%"

REM 2. Copy core files
echo [INFO] Copying core files...
xcopy "main_pyqt.py" "%DIST_DIR%\" /y >nul
xcopy "main_pyqt.bat" "%DIST_DIR%\" /y >nul
xcopy "start.bat" "%DIST_DIR%\" /y >nul
xcopy "get_machine_id.bat" "%DIST_DIR%\" /y >nul
xcopy "requirements.txt" "%DIST_DIR%\" /y >nul
xcopy "README.md" "%DIST_DIR%\" /y >nul
xcopy "ffmpeg.exe" "%DIST_DIR%\" /y >nul

REM 3. Copy source code (src directory)
echo [INFO] Copying source code...
xcopy "src" "%DIST_DIR%\src" /s /e /i /y >nul

REM 4. Create necessary empty directories
echo [INFO] Creating data directories...
mkdir "%DIST_DIR%\data"
mkdir "%DIST_DIR%\data\cache"
mkdir "%DIST_DIR%\data\audio"
mkdir "%DIST_DIR%\data\subtitles"
mkdir "%DIST_DIR%\data\summaries"
mkdir "%DIST_DIR%\data\asr_cache"
mkdir "%DIST_DIR%\data\video"
mkdir "%DIST_DIR%\data\images"
mkdir "%DIST_DIR%\logs"

REM 5. Clean unnecessary files (__pycache__ etc.)
echo [INFO] Cleaning temp files...
pushd "%DIST_DIR%"
for /d /r %%d in (__pycache__) do @if exist "%%d" rd /s /q "%%d"
del /s /q *.pyc 2>nul
popd

REM 6. Create zip archive
echo [INFO] Generating zip archive (please wait)...
powershell -command "Compress-Archive -Path '%DIST_DIR%' -DestinationPath '%ZIP_FILE%'"

echo.
echo =======================================================
echo  Package complete!
echo.
echo  Release package: %ZIP_FILE%
echo  Extracted directory: %DIST_DIR%
echo.
echo  Note: 'tools' directory has been excluded (prevent key leak)
echo =======================================================
echo.
pause
