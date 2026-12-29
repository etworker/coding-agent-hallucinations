@echo off
setlocal
if "%LAZARUS_DIR%"=="" set LAZARUS_DIR=%USERPROFILE%\tools\lazarus48
set LAZBUILD=%LAZARUS_DIR%\lazbuild.exe
set PROJ=%~dp0LanBox.lpi
if "%1"=="64" goto build64
if not exist "%~dp0bin" mkdir "%~dp0bin"
"%LAZBUILD%" --lazarusdir="%LAZARUS_DIR%" --cpu=i386 --os=win32 -B --opt="-O2 -g- -Xs -XX -FEbin -olanbox.exe" "%PROJ%"
if errorlevel 1 exit /b 1
del /q "%~dp0bin\lanbox.dbg" 2>nul
echo [OK] LanBox 32-bit: %~dp0bin\lanbox.exe
exit /b 0
:build64
if not exist "%~dp0bin64" mkdir "%~dp0bin64"
"%LAZBUILD%" --lazarusdir="%LAZARUS_DIR%" --cpu=x86_64 --os=win64 -B --opt="-O2 -g- -Xs -XX -FEbin64 -olanbox.exe" "%PROJ%"
if errorlevel 1 exit /b 1
echo [OK] LanBox 64-bit: %~dp0bin64\lanbox.exe
exit /b 0