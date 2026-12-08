@echo off
chcp 65001 >nul
cd /d "%~dp0"
python main.py
if %errorlevel% neq 0 (
    echo.
    echo [错误] 启动失败，错误码: %errorlevel%
    pause
)
