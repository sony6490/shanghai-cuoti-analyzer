@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动【上海初高中错题分析系统】...
python server.py
pause
