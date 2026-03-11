@echo off
setlocal
set PYTHONHOME=
set PYTHONPATH=
set "PYEXE=C:\Users\VineeshaVilla\AppData\Local\Programs\Python\Python39\python.exe"
if not "%SILHOUETTE_PYTHON_EXE%"=="" set "PYEXE=%SILHOUETTE_PYTHON_EXE%"
rem Prepend Python dirs to PATH so OpenEXR/imageio DLLs are found when launched from Silhouette
for %%F in ("%PYEXE%") do set "PYDIR=%%~dpF"
if defined PYDIR set "PATH=%PYDIR%;%PYDIR%Library\bin;%PATH%"
"%PYEXE%" -E "%~dp0bbox_ofx_helper.py" %*
exit /b %ERRORLEVEL%
