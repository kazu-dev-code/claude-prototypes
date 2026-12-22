@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\ready.txt" goto run
set PY=
for %%v in (3.11 3.12 3.13) do (py -%%v -c "" >nul 2>nul && set PY=%%v)
if "%PY%"=="" goto nopython
echo Setting up. This takes several minutes the first time...
if not exist ".venv\Scripts\python.exe" py -%PY% -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo ok>".venv\ready.txt"
:run
".venv\Scripts\python.exe" server.py
pause
exit /b
:nopython
type python.txt
pause
exit /b 1
:failed
echo Setup failed. Check your internet connection and try again.
pause
exit /b 1
