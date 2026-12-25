@echo off
rem Connects the site to TWS: prices, Greeks, account totals, and paper orders you approved on the site.
rem Close the window to stop.
title Nalpha Live
cd /d "%~dp0backend"
.venv\Scripts\python.exe -m nalpha.cli live
pause
