@echo off
chcp 65001 >nul
cd /d "C:\Users\23385\.claude\skills\wechat-summarizer\scripts"
"C:\Users\23385\AppData\Local\Programs\Python\Python312\python.exe" main.py >> "C:\wechat-summaries\run_log.txt" 2>&1
