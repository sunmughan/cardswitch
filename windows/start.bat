@echo off
title CardSwitch
cd /d "%~dp0"

set "PY="
where python >nul 2>nul
if not errorlevel 1 set "PY=python"
if not defined PY (
  where py >nul 2>nul
  if not errorlevel 1 set "PY=py -3"
)
if not defined PY (
  echo Python nahi mila. Pehle python.org se Python install karo,
  echo install ke time "Add python.exe to PATH" par tick lagao.
  pause
  exit /b 1
)

echo Zaroori library check ho rahi hai, pehli baar thoda time lagega...
%PY% -m pip install --quiet --upgrade -r requirements.txt
if errorlevel 1 (
  echo Library install nahi hui. Internet check karke dobara chalao.
  pause
  exit /b 1
)

echo.
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo Hardware encoder ke liye ffmpeg lag raha hai, pehli baar time lagega...
  winget install --id Gyan.FFmpeg -e --silent --accept-source-agreements --accept-package-agreements
)
echo.
echo CardSwitch khul raha hai.
echo Windows Firewall puche to "Allow access" dabana.
echo Window me Start dabao, phir phone me address aur pair code daalo.
echo.
%PY% app.py
if errorlevel 1 pause
