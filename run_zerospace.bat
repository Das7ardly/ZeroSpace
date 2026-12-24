@echo off
setlocal
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% -c "import PySide6" >nul 2>nul || (
  echo Installing PySide6 ^(one time, about 60 MB^)...
  %PY% -m pip install --user -r requirements.txt || (pause & exit /b 1)
)
%PY% main.py %*
if errorlevel 1 pause
