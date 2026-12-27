@echo off
setlocal EnableExtensions DisableDelayedExpansion
if "%~1"=="" (
    echo Usage: Setup.cmd "path to your EXE, folder, ISO or ZIP" --work "new external directory" 1>&2
    exit /b 2
)
set "PYTHONDONTWRITEBYTECODE=1"
python "%~dp0run_lift.py" %*
exit /b %errorlevel%
