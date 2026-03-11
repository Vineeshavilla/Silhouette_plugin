@echo off
:: ============================================================
:: install.bat — Installs MyTest.ofx into the system-wide
:: OFX plugins folder. Auto-requests Admin elevation.
:: Run AFTER build.bat has completed successfully.
:: ============================================================

:: ---- Auto-elevate to Administrator --------------------------
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting Administrator privileges...
    powershell -NoProfile -Command ^
        "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
:: -------------------------------------------------------------

setlocal
set "PROJ_DIR=%~dp0"
set "RELEASE_DIR=%PROJ_DIR%Release"
set "BUNDLE_DIR=C:\Program Files\Common Files\OFX\Plugins\MyTest.ofx.bundle\Contents\Win64"
set "DEST_OFX=%BUNDLE_DIR%\MyTest.ofx"

:: Build may output MyTest.ofx or MyTest.dll depending on MSBuild version
if exist "%RELEASE_DIR%\MyTest.ofx" (
    set "SOURCE_PLUGIN=%RELEASE_DIR%\MyTest.ofx"
) else if exist "%RELEASE_DIR%\MyTest.dll" (
    set "SOURCE_PLUGIN=%RELEASE_DIR%\MyTest.dll"
) else (
    set "SOURCE_PLUGIN="
)

echo ============================================================
echo  MyTest OFX Plugin — Install  [Running as Administrator]
echo ============================================================
echo.

:: Check the plugin was built
if not defined SOURCE_PLUGIN (
    echo [ERROR] Built plugin not found in %RELEASE_DIR%
    echo         Looking for: MyTest.ofx or MyTest.dll
    echo.
    echo         Please run build.bat first.
    pause
    exit /b 1
)
echo [OK] Using: %SOURCE_PLUGIN%
echo.

echo [1/3] Creating OFX bundle folder...
if not exist "%BUNDLE_DIR%" (
    mkdir "%BUNDLE_DIR%"
    echo [OK] Created: %BUNDLE_DIR%
) else (
    echo [OK] Folder already exists.
)
echo.

echo [2/3] Closing Silhouette (if running)...
taskkill /IM "Silhouette.exe" /F >nul 2>&1
taskkill /IM "sfx.exe"        /F >nul 2>&1
timeout /t 1 /nobreak >nul
echo [OK] Done.
echo.

echo [3/3] Installing plugin...
copy /Y "%SOURCE_PLUGIN%" "%DEST_OFX%"

if errorlevel 1 (
    echo.
    echo [ERROR] Copy failed. The file may still be locked.
    echo         Make sure Silhouette is fully closed and try again.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  Installation successful!
echo.
echo  Installed to:
echo    %DEST_OFX%
echo.
echo  Next steps:
echo    1. Open Boris FX Silhouette
echo    2. Open or create a project with a clip
echo    3. In the Nodes panel, click the OFX tab
echo    4. You will see "MyTest OFX Plugin"
echo    5. Drag it onto the node graph
echo    6. Select the node to see the Parameters panel
echo ============================================================
echo.
pause
endlocal
