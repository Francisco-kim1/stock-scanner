@echo off
chcp 65001 >nul
echo 매집 스캐너 설치를 시작합니다...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
pause
