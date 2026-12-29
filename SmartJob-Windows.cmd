@echo off
setlocal
set "SMARTJOB_DEFAULT_ACTION="
cd /d "%~dp0"
if not "%~1"=="" goto select_python
if exist ".venv\Scripts\python.exe" goto select_python
set "SMARTJOB_DEFAULT_ACTION=setup"
goto launch_py

:select_python
if /i "%~1"=="setup" goto launch_py
if exist ".venv\Scripts\python.exe" goto launch_venv

:launch_py
where py.exe >nul 2>nul
if errorlevel 1 goto launch_python
py -3.12 -c "import sys" >nul 2>nul
if errorlevel 1 goto launch_py_any
py -3.12 scripts\windows.py %SMARTJOB_DEFAULT_ACTION% %*
exit /b %errorlevel%

:launch_py_any
py -3 scripts\windows.py %SMARTJOB_DEFAULT_ACTION% %*
exit /b %errorlevel%

:launch_python
python scripts\windows.py %SMARTJOB_DEFAULT_ACTION% %*
exit /b %errorlevel%

:launch_venv
".venv\Scripts\python.exe" scripts\windows.py %*
exit /b %errorlevel%
