@echo off
setlocal
set "PYTHONUTF8=1"
set "TEMPLE_DB=%LOCALAPPDATA%\YeonhwaTemple\office.db"
set "TEMPLE_BACKUPS=%LOCALAPPDATA%\YeonhwaTemple\backups"
set "TEMPLE_PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
set "TEMPLE_PY_ARGS="

if not exist "%TEMPLE_PY%" (
    where py.exe >nul 2>nul
    if errorlevel 1 (
        set "TEMPLE_PY=python.exe"
    ) else (
        set "TEMPLE_PY=py.exe"
        set "TEMPLE_PY_ARGS=-3"
    )
)

if /i "%~1"=="--check" (
    "%TEMPLE_PY%" %TEMPLE_PY_ARGS% "%~dp0..\prototype\run.py" --live --db "%TEMPLE_DB%" --check
) else (
    "%TEMPLE_PY%" %TEMPLE_PY_ARGS% "%~dp0..\prototype\run.py" --live --db "%TEMPLE_DB%" --open-browser --backup-on-exit "%TEMPLE_BACKUPS%"
)
set "TEMPLE_RESULT=%ERRORLEVEL%"
if not "%TEMPLE_RESULT%"=="0" if /i not "%~1"=="--check" pause
exit /b %TEMPLE_RESULT%
