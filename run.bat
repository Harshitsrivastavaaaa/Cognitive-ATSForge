@echo off
cd /d "%~dp0"
if not exist .venv (
  echo Creating virtual environment...
  python -m venv .venv || goto :error
  .venv\Scripts\python -m pip install --upgrade pip >nul
  .venv\Scripts\python -m pip install -r requirements.txt || goto :error
)
ollama list | findstr /b "gemma3:1b" >nul || (
  echo Downloading the gemma3:1b model ^(one time, ~800 MB^)...
  ollama pull gemma3:1b
)
start "" http://127.0.0.1:5000
.venv\Scripts\python app.py
goto :eof
:error
echo Setup failed. Make sure Python 3.10+ is installed and on PATH.
pause
