@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 goto nopython
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --clean --windowed --name TajdaraMM --collect-all ccxt --collect-all pyqtgraph app.py
if errorlevel 1 goto failed
echo.
echo DONE. Your program is here: dist\TajdaraMM\TajdaraMM.exe
echo Copy the whole folder dist\TajdaraMM to any Windows PC.
pause
exit /b 0
:nopython
echo Python is not installed. Install Python 3.10 or newer from python.org and enable Add Python to PATH, then run this file again.
pause
exit /b 1
:failed
echo Build failed. Send the error text above to get help.
pause
exit /b 1
