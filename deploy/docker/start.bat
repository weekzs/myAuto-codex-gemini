@echo off
setlocal EnableExtensions
title LingYi Notes - Docker Account Service

cd /d "%~dp0\..\.."

set "PRIVATE_KEY=data\activation\secure\activation_private.pem"
set "PUBLIC_KEY=data\activation\secure\activation_public.pem"

echo ========================================
echo LingYi Notes - Docker Account Service
echo ========================================
echo.

if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
        echo [OK] Created .env from .env.example
    ) else (
        echo [WARN] .env.example was not found. Docker Compose will use defaults.
    )
)

if not exist "%PRIVATE_KEY%" (
    echo [INFO] Service private key is missing. Generating a new key pair...
    call conda activate myAuto 2>nul
    if errorlevel 1 (
        echo [INFO] Conda environment myAuto was not activated. Using current Python.
    ) else (
        echo [OK] Conda environment myAuto activated.
    )

    python tools\activation_admin.py write-keypair --private-output "%PRIVATE_KEY%" --public-output "%PUBLIC_KEY%"
    if errorlevel 1 (
        echo.
        echo [ERROR] Failed to generate service key files.
        echo         Open manage.bat and generate the service key manually.
        echo.
        pause
        exit /b 1
    )
)

set "DOCKER_COMPOSE=docker compose"
docker compose version >nul 2>nul
if errorlevel 1 (
    docker-compose version >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] Docker Compose is not available.
        echo         Start Docker Desktop and make sure docker compose works.
        echo.
        pause
        exit /b 1
    )
    set "DOCKER_COMPOSE=docker-compose"
)

echo [INFO] Starting account service...
%DOCKER_COMPOSE% up -d --build
if errorlevel 1 (
    echo.
    echo [ERROR] Docker service failed to start.
    echo.
    pause
    exit /b 1
)

echo.
echo [OK] Account service is running.
echo Health check : http://127.0.0.1:18743/healthz
echo Admin setup  : http://127.0.0.1:18743/admin/register
echo Admin login  : http://127.0.0.1:18743/admin/login
echo.
pause
exit /b 0
