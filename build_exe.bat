@echo off
chcp 65001 >nul
echo [*] Установка сборщика PyInstaller...
pip install pyinstaller --quiet

echo [*] Сборка ClaudeLocalStudio.exe (подождите 1-2 минуты)...
pyinstaller --noconfirm --onefile --windowed --name "ClaudeLocalStudio" claude_ai.py

echo [+] Готово! Ваш файл лежит в папке dist\ClaudeLocalStudio.exe
pause
