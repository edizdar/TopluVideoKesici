@echo off
chcp 65001 >nul
title Toplu Video Kesici (Avidemux)
cd /d "%~dp0"
python main.py
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Bir hata olustu. Cikmak icin bir tusa basin...
    pause >nul
)
