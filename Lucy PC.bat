@echo off
rem Lucy'nin bilgisayar sayfasini (/pc) varsayilan tarayicida acar. Lucy calisiyor olmali.
cd /d "%~dp0"
python tools\open_pc_panel.py
if errorlevel 1 pause
