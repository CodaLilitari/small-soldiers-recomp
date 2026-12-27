@echo off
setlocal EnableExtensions DisableDelayedExpansion
if "%~1"=="" goto usage
if "%~2"=="" goto usage
if "%~3"=="" goto usage
if "%~4"=="chaos-island" goto args
if "%~4"=="small-soldiers" goto args
:usage
echo Usage: build.cmd TOOLKIT_DIR GEN_DIR EXTERNAL_BUILD_DIR chaos-island^|small-soldiers 1>&2
exit /b 2

:args
set "BASE_ROOT=%~dp0."
set "BASE_KIT=%~f1"
set "BASE_GEN=%~f2"
set "BASE_OUT=%~f3"
set "BASE_GAME=%~4"
set "BASE_VS=%VSINSTALLDIR%"
if defined BASE_VS if exist "%BASE_VS%\VC\Auxiliary\Build\vcvarsall.bat" goto vcenv
set "BASE_VS="
set "LOCATOR=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%LOCATOR%" goto missing
for /f "usebackq delims=" %%V in (`"%LOCATOR%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "BASE_VS=%%V"
if not defined BASE_VS goto missing

:vcenv
rem Use a 64-bit compiler process to compile the generated C for 32-bit Windows.
call "%BASE_VS%\VC\Auxiliary\Build\vcvarsall.bat" amd64_x86 >nul || exit /b 1
set "CC=cl"
cmake -S "%BASE_ROOT%" -B "%BASE_OUT%" -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo ^
  "-DPCRECOMP:PATH=%BASE_KIT%" "-DGEN_DIR:PATH=%BASE_GEN%" "-DGAME_ID:STRING=%BASE_GAME%" || exit /b 1
cmake --build "%BASE_OUT%" --target baseline --parallel 2 || exit /b 1
exit /b 0

:missing
echo Install Visual Studio C++ x86/x64 Build Tools with CMake and Ninja. 1>&2
exit /b 1
