@echo off
chcp 65001 >nul
title Claude Local Studio

echo [*] Запуск Claude Local Studio...
python claude_ai.py

if %errorlevel% neq 0 (
    echo.
    echo [!] Ошибка при запуске. Убедитесь, что Python установлен и добавлен в PATH.
    pause
)
