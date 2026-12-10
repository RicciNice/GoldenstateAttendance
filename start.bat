@echo off
title Goldenstate Attendance System
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (
    python server.py
) else (
    where py >nul 2>nul
    if %errorlevel%==0 (
        py server.py
    ) else (
        echo Python is not installed. Install it from https://www.python.org/downloads/
        echo or open this folder in VS Code and use the "Live Server" extension.
        pause
    )
)
