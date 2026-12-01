@echo off
rem اگر برنامه مشکل داشت، این فایل پیام خطا و لاگ را در کنسول نشان می‌دهد
cd /d "%~dp0"
python.exe main.py
pause
