@echo off
setlocal
cd /d "%~dp0"
if exist "runtime\python.exe" (
  "runtime\python.exe" -I -c "import os,sys,runpy;sys.path.insert(0,os.getcwd());sys.argv=['service.py','--open'];runpy.run_module('service',run_name='__main__')"
) else (
  python app.py --open
)
if errorlevel 1 pause
