@echo off
rem D2 Mod Kit - double-click to check that this kit is exactly the official, signed release.
rem (The same as typing  python d2mod.py verify  in this folder. It only reads files; it changes nothing.)
title D2 Mod Kit - verify
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (
    python d2mod.py verify
) else (
    where py >nul 2>nul
    if %errorlevel%==0 (
        py d2mod.py verify
    ) else (
        echo Python was not found. Install Python 3 from python.org and tick "Add python.exe to PATH".
    )
)
echo.
pause
