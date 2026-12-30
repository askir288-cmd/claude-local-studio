@echo off
chcp 65001 >nul
title Claude Local Studio — Turbo Start

py -c "import llama_cpp, customtkinter, psutil, huggingface_hub, hf_transfer" >nul 2>&1
if %errorlevel% neq 0 (
    echo [*] Установка турбо-модулей для Python 3.12...
    py -m pip install --prefer-binary llama-cpp-python customtkinter psutil huggingface-hub hf-transfer
)

echo [+] Мгновенный запуск интерфейса...
start "" pyw claude_ai.py
exit
