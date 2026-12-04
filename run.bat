@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv goto setup
goto run
:setup
python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
goto start
:run
call .venv\Scripts\activate.bat
:start
python app.py
pause
