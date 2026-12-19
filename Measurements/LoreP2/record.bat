@echo off
cd /d "%~dp0"
python record.py
if errorlevel 1 pause
