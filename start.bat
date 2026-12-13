@echo off
chcp 65001 >nul
cd /d %~dp0
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1

rem usage: start.bat [port] [nobrowser]
set PORT=8090
if not "%~1"=="" set PORT=%~1
set OPENBROWSER=1
if /i "%~2"=="nobrowser" set OPENBROWSER=0

rem ---- 1. pick python: .\.venv -> ..\ai-news-backend\.venv -> system python ----
set PY=
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
if not defined PY if exist ..\ai-news-backend\.venv\Scripts\python.exe set PY=..\ai-news-backend\.venv\Scripts\python.exe
if not defined PY set PY=python
echo [1/3] python = %PY%

rem ---- 2. check deps ----
%PY% -c "import fastapi, uvicorn, sqlalchemy, aiomysql, redis, chromadb" 2>nul
if errorlevel 1 (
  echo.
  echo [ERROR] missing dependencies for: %PY%
  echo   fix: %PY% -m pip install -r requirements.txt
  echo   or : python -m venv .venv ^&^& .venv\Scripts\python -m pip install -r requirements.txt
  echo.
  pause
  exit /b 1
)

rem ---- 3. check .env ----
if not exist .env (
  echo [WARN] .env not found, copying from .env.example ... please fill DEEPSEEK_API_KEY and DB_URL
  copy .env.example .env >nul
  notepad .env
  exit /b 1
)

echo [2/3] MySQL and Redis services must be running
echo [3/3] starting on port %PORT%
echo.
echo   demo      http://127.0.0.1:%PORT%/demo/
echo   api docs  http://127.0.0.1:%PORT%/docs
echo   health    http://127.0.0.1:%PORT%/healthz
echo.
echo   press Ctrl+C to stop
echo.

if "%OPENBROWSER%"=="1" start "" /min cmd /c "ping -n 6 127.0.0.1 >nul & explorer http://127.0.0.1:%PORT%/demo/"

%PY% -m uvicorn main:app --host 127.0.0.1 --port %PORT%
pause
