@echo off
setlocal
cd /d "%~dp0."

rem Prefer bundled runtime, then system Python
if exist "%~dp0runtime\python\python.exe" (
  set "PY=%~dp0runtime\python\python.exe"
  goto found
)
if defined NYH_PYTHON (
  set "PY=%NYH_PYTHON%"
  goto found
)
where python >nul 2>nul
if errorlevel 1 goto trypy
set "PY=python"
goto found

:trypy
where py >nul 2>nul
if errorlevel 1 goto nopython
set "PY=py -3"
goto found

:found
if not "%~1"=="" goto passthru

:menu
cls
echo.
echo   NingYao Harness
echo   ----------------
echo   [1] Desktop (GUI window)
echo   [2] Chat (CLI)
echo   [3] Web UI  http://127.0.0.1:8899
echo   [4] QQ Bot
echo   [5] Scheduler  (cron jobs)
echo   [6] Merge memory now
echo   [7] Status
echo   [8] Self test
echo   [0] Exit
echo.
set /p "SEL=Choose: "
if "%SEL%"=="1" goto desktop
if "%SEL%"=="2" goto chat
if "%SEL%"=="3" goto web
if "%SEL%"=="4" goto qq
if "%SEL%"=="5" goto sched
if "%SEL%"=="6" goto merge
if "%SEL%"=="7" goto status
if "%SEL%"=="8" goto selftest
if "%SEL%"=="0" goto end
goto menu

:desktop
if exist "%PY%" (
  set "PYW=%PY:python.exe=pythonw.exe%"
  if not exist "%PYW%" set "PYW=%PY%"
  start "" "%PYW%" "%~dp0main.py" --desktop
) else (
  start "" %PY% "%~dp0main.py" --desktop
)
goto menu

:chat
"%PY%" "%~dp0main.py"
goto menu

:web
"%PY%" "%~dp0main.py" --web
goto menu

:qq
"%PY%" "%~dp0main.py" --qq
goto menu

:sched
"%PY%" "%~dp0main.py" --sched
goto menu

:merge
"%PY%" "%~dp0main.py" --merge
pause
goto menu

:status
"%PY%" "%~dp0main.py" --status
pause
goto menu

:selftest
"%PY%" "%~dp0main.py" --selftest
pause
goto menu

:passthru
"%PY%" "%~dp0main.py" %*
goto end

:nopython
echo.
echo  [X] Python not found.
echo      Install Python 3.10+ from https://www.python.org/downloads/
echo      or put a portable python at runtime\python\python.exe
echo.
pause

:end
endlocal
