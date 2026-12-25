@echo off
rem Feeds the Screener with prices from TWS. Read-only. Close the window to stop.
title Nalpha Live
cd /d "%~dp0backend"
.venv\Scripts\python.exe -m nalpha.cli live
pause
