@echo off
cd /d "%~dp0"
title Lucy
rem Lucy SISTEM Python 3.12 ile calisir (.venv eksik, kullanilmiyor). 'py -3.12' PATH degisse de dogru surumu bulur.
set "PY=python"
where py >nul 2>nul && set "PY=py -3.12"
%PY% -c "import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 1)" 2>nul
if errorlevel 1 (
    echo [HATA] Python 3.12 bulunamadi. https://www.python.org adresinden 3.12 kur.
    pause
    exit /b 1
)
%PY% -c "import PySide6, fastapi, uvicorn, pyaudiowpatch, faster_whisper, openai" 2>nul
if errorlevel 1 (
    echo [HATA] Eksik paket var. Kurmak icin:  %PY% -m pip install -r requirements.lock
    pause
    exit /b 1
)
rem G-SEC acildi (Eray 2026-11-24: "ozerkligi acalim"). Ozerklik ve gorev motoru YALNIZ bu baslaticidan acilir;
rem kod varsayilanlari kapali kalir, Lucy tercih dosyasindan kendi ozerkligini acip kapatamaz. Kapatmak icin 0 yap.
set "JARVIS_OZERKLIK_ENABLED=1"
set "JARVIS_TASK_ENGINE_ENABLED=1"
%PY% run_jarvis3d.py
pause
