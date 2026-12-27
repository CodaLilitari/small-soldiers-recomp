@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PYTHONDONTWRITEBYTECODE=1"
where py.exe >nul 2>nul
if errorlevel 1 goto fallback
py -3.13 -I -B -c "import sys;sys.exit(sys.maxsize < 2**32)" >nul 2>nul
if errorlevel 1 goto fallback
py -3.13 -I -B "%~dp0launcher\launch.py" %*
goto done
:fallback
python -I -B "%~dp0launcher\launch.py" %*
:done
set "RESULT=%errorlevel%"
if not "%RESULT%"=="0" if "%~1"=="" pause
exit /b %RESULT%
