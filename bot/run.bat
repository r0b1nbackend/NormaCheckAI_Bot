@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .env (copy .env.example .env & notepad .env)
python -m pip install -r requirements.txt
python main.py
pause
