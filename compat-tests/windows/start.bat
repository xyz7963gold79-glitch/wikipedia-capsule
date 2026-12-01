@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 goto usepython
py -3 "ai-pc\start.py"
goto finish
:usepython
python "ai-pc\start.py"
:finish
echo.
echo === Finished. Press any key to close this window. ===
pause >nul
