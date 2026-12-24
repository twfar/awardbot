@echo off
cd /d "%~dp0"
python app/config.py && python app/run.py
pause
