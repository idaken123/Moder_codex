@echo off
set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "PYTHONPATH=%ROOT%\.python_packages;%ROOT%"
set "PYTHON=%ROOT%\pybundle\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
cd /d "%ROOT%"
"%PYTHON%" -m uvicorn math_modeling_agent.main:app --host 127.0.0.1 --port 18088 > "%ROOT%\server.out.log" 2> "%ROOT%\server.err.log"
