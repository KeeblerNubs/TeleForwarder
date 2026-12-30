@echo off
cd /d "%~dp0"
where py >nul 2>nul && (py -3 telegram_forwarder.py --setup & exit /b)
python --version >nul 2>nul && (python telegram_forwarder.py --setup & exit /b)
echo Python is not installed yet.
echo Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
echo Then double-click this file again.
pause
