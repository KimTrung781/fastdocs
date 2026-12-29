@echo off
rem Double-click this file to build the WiWiPhotography installer (needs Python 3.9+ and Node.js 22+ on this PC).
rem Options can be added after it in a Command Prompt, for example:  build\build-installer.bat --from stage
setlocal
cd /d "%~dp0.."
set "LOGDIR=C:\fdbuild"
if defined FASTDOCS_WORK set "LOGDIR=%FASTDOCS_WORK%"
set PYCMD=
where python >nul 2>nul && set PYCMD=python
if not defined PYCMD where py >nul 2>nul && set PYCMD=py -3
if not defined PYCMD (
  echo Python 3.9 or newer is needed to run the build. Install it from https://www.python.org and try again.
  pause
  exit /b 1
)
%PYCMD% build\build_windows.py %*
if errorlevel 1 (
  echo.
  echo THE BUILD STOPPED. Read the messages above, fix the problem and run this file again.
  echo Everything it printed is also saved in %LOGDIR%\build.log
  pause
  exit /b 1
)
echo.
echo Finished. The installer is in %LOGDIR%\out
pause
