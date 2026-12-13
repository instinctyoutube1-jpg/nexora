@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Nexora - تليجرام (الموبايل)
echo ==========================================================
echo    نيكسورا — التحكم من الموبايل عن طريق بوت تليجرام
echo    (محتاج NEXORA_TELEGRAM_TOKEN و NEXORA_TELEGRAM_USER_ID في .env)
echo ==========================================================
python -m nexora --telegram
pause
