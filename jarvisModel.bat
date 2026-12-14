@echo off
cd /d "%~dp0"
title Lucy
rem Sistem Python 3.12 (.venv yok). Paket kontrolu find_spec ile (import yok).
set "PY=python"
where py >nul 2>nul && set "PY=py -3.12"
%PY% -c "import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 1)" 2>nul
if errorlevel 1 (
    echo [HATA] Python 3.12 bulunamadi. https://www.python.org adresinden 3.12 kur.
    pause
    exit /b 1
)
%PY% -c "import importlib.util as u;raise SystemExit(any(u.find_spec(m) is None for m in ('PySide6','fastapi','uvicorn','pyaudiowpatch','faster_whisper','openai')))" 2>nul
if errorlevel 1 (
    echo [HATA] Eksik paket var. Kurmak icin:  %PY% -m pip install -r requirements.lock
    pause
    exit /b 1
)
rem G-SEC acildi (Eray 2026-11-24: "ozerkligi acalim"). Ozerklik ve gorev motoru YALNIZ bu baslaticidan acilir;
rem Kod varsayilani kapali; Lucy bunu acip kapatamaz. Kapatmak icin 0 yap.
set "JARVIS_OZERKLIK_ENABLED=1"
set "JARVIS_TASK_ENGINE_ENABLED=1"
rem Sade baglam (Eray 2026-12-14, kor testte kazandi): her turda kisa blok, hafizaya kendisi bakar. Eski hal icin 0 yap.
set "JARVIS_PROMPT_LEAN=1"
rem Gulme algisi (Eray 2026-12-15: "gulme algisi istiyorum"). Once olcer; esik gercek kayitlarla ayarlaninca ona baglanir.
set "JARVIS_LAUGHTER_ENABLED=1"
rem Telefondaki Admin > Yeniden baslat: sunucu logs\restart.flag yazar ve kapanir; bu dongu Lucy'yi yeniden acar.
rem (Ayri surecle yeniden baslatma calismadi: cocuk surecler onunla olur.)                    
if exist "logs\restart.flag" del "logs\restart.flag"
:run
%PY% run_jarvis3d.py
set "LUCY_EXIT=%ERRORLEVEL%"
rem Cikis nedenine tools\launch_guard.py karar verir (2026-11-29, hafta icin dayaniklilik): admin yeniden baslatma ya da
rem beklenmedik cokme -> geri cekilmeyle yeniden ac (iz: logs\launcher.jsonl); Eray'in bilerek kapatmasi (kod 0) -> kapali kal.
%PY% tools\launch_guard.py after %LUCY_EXIT%
set "GUARD=%ERRORLEVEL%"
if "%GUARD%"=="10" goto run
if "%GUARD%"=="0" goto done
rem Bekci kendisi calismadiysa: Lucy bilerek kapanmadiysa 30 sn sonra yine ac.
if "%LUCY_EXIT%"=="0" goto done
timeout /t 30 /nobreak >nul
goto run
:done
pause
