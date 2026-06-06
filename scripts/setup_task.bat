@echo off
echo ========================================
echo   WeChat Daily Summary - Task Setup
echo ========================================
echo.

set "PYTHON=%USERPROFILE%\AppData\Local\Programs\Python\Python313\python.exe"
set "SCRIPT=%~dp0main.py"

echo Python: %PYTHON%
echo Script: %SCRIPT%
echo Run at: 21:00 daily
echo.

echo Creating scheduled task...
schtasks /Create /SC DAILY /TN WeChatDailySummary /TR "\"%PYTHON%\" \"%SCRIPT%\"" /ST 21:00 /F

if %ERRORLEVEL% EQU 0 (
    echo.
    echo [OK] Task installed successfully!
    echo.
    echo Check : schtasks /Query /TN WeChatDailySummary
    echo Delete: schtasks /Delete /TN WeChatDailySummary /F
    echo Test  : "%PYTHON%" "%SCRIPT%"
) else (
    echo.
    echo [FAIL] Please run this script as Administrator
    echo        Right-click setup_task.bat -^> Run as Administrator
)

pause
