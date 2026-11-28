@echo off
setlocal
cd /d "%~dp0."

rem 优先用内置运行时（便携包自带），其次系统 Python
if exist "%~dp0runtime\python\python.exe" (
  set "PY=%~dp0runtime\python\python.exe"
  goto run
)
if defined NYH_PYTHON (
  set "PY=%NYH_PYTHON%"
  goto run
)
where python >nul 2>nul
if errorlevel 1 goto trypy
set "PY=python"
goto run

:trypy
where py >nul 2>nul
if errorlevel 1 goto nopython
set "PY=py -3"
goto run

:run
"%PY%" "%~dp0main.py" %*
goto end

:nopython
echo.
echo  [X] 没找到 Python。
echo      装 Python 3.10+ 后重跑，或把便携版 python 放到 runtime\python\python.exe。
echo      下载：https://www.python.org/downloads/
echo.
pause

:end
endlocal
