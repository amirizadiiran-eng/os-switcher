@echo off
cd /d "%~dp0"
python -m pip install pymobiledevice3
python app.py
pause
