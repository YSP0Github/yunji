@echo off
rem 云记 · 文本加工台 启动器
pushd "%~dp0"
set "PY=G:\miniconda3\envs\python_3.11\pythonw.exe"
if not exist "%PY%" set "PY=pythonw"
start "" "%PY%" -m yunji %*
popd
