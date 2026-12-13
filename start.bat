@echo off
chcp 65001 >nul
cd /d %~dp0
set PYTHONIOENCODING=utf-8

set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe

echo.
echo   演示页： http://127.0.0.1:8090/demo/
echo   接口文档： http://127.0.0.1:8090/docs
echo   健康检查： http://127.0.0.1:8090/healthz
echo.
echo 按 Ctrl+C 停止服务
echo.

start "" http://127.0.0.1:8090/demo/
%PY% -m uvicorn main:app --host 127.0.0.1 --port 8090
pause
