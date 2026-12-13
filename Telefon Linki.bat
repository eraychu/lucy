@echo off
rem Telefonda Lucy'yi acan baglantiyi (anahtar icerir) bir pencerede gosterir. Log'a ve konsola yazilmaz.
cd /d "%~dp0"
start "" pythonw tools\phone_link.py
