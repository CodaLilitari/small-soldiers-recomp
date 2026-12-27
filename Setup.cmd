@echo off
setlocal EnableExtensions DisableDelayedExpansion
if "%~1"=="" goto launcher
set "PYTHONDONTWRITEBYTECODE=1"
python "%~dp0run_lift.py" %*
exit /b %errorlevel%
:launcher
call "%~dp0Play.cmd" --setup
set "RESULT=%errorlevel%"
if not "%RESULT%"=="0" pause
exit /b %RESULT%
