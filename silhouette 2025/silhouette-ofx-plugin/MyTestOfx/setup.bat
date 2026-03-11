@echo off
:: ============================================================
:: setup.bat — Downloads the OpenFX SDK headers into this
:: project folder so the build works on any machine.
:: No git required. Run this ONCE before building.
:: ============================================================

setlocal
set "PROJ_DIR=%~dp0"
set "OFX_DIR=%PROJ_DIR%openfx"
set "OFX_INCLUDE=%OFX_DIR%\include"
set "ZIP_URL=https://github.com/ofxa/openfx/archive/refs/heads/main.zip"
set "ZIP_FILE=%PROJ_DIR%openfx_sdk.zip"

echo ============================================================
echo  MyTest OFX Plugin — Setup
echo ============================================================
echo.

:: Check if headers already exist
if exist "%OFX_INCLUDE%\ofxCore.h" (
    echo [OK] OpenFX SDK headers already present at:
    echo      %OFX_INCLUDE%
    echo.
    echo Nothing to do. You can run build.bat now.
    goto :done
)

echo [1/3] Downloading OpenFX SDK from GitHub...
echo       URL: %ZIP_URL%
echo.

powershell -NoProfile -Command ^
    "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; " ^
    "Invoke-WebRequest -Uri '%ZIP_URL%' -OutFile '%ZIP_FILE%' -UseBasicParsing"

if not exist "%ZIP_FILE%" (
    echo.
    echo [ERROR] Download failed. Check your internet connection and try again.
    pause
    exit /b 1
)

echo [OK] Download complete.
echo.
echo [2/3] Extracting SDK headers...

:: Extract the zip using PowerShell
if exist "%PROJ_DIR%openfx_sdk_extracted" rmdir /s /q "%PROJ_DIR%openfx_sdk_extracted"

powershell -NoProfile -Command ^
    "Expand-Archive -Path '%ZIP_FILE%' -DestinationPath '%PROJ_DIR%openfx_sdk_extracted' -Force"

if not exist "%PROJ_DIR%openfx_sdk_extracted" (
    echo [ERROR] Extraction failed.
    pause
    exit /b 1
)

echo [OK] Extraction complete.
echo.
echo [3/3] Installing headers to project folder...

:: Create the include directory
if not exist "%OFX_INCLUDE%" mkdir "%OFX_INCLUDE%"

:: Copy only the required .h headers from the extracted folder
:: GitHub zip extracts to openfx-main\include\
xcopy /Y /Q "%PROJ_DIR%openfx_sdk_extracted\openfx-main\include\*.h" "%OFX_INCLUDE%\"

if not exist "%OFX_INCLUDE%\ofxCore.h" (
    echo [ERROR] Headers not found after extraction. Folder structure may have changed.
    echo         Expected: openfx-main\include\*.h inside the ZIP.
    pause
    exit /b 1
)

:: Clean up temporary files
del /Q "%ZIP_FILE%"
rmdir /s /q "%PROJ_DIR%openfx_sdk_extracted"

echo.
echo ============================================================
echo  Setup complete!
echo  Headers installed to:
echo    %OFX_INCLUDE%
echo.
echo  Next step: run build.bat
echo ============================================================

:done
echo.
pause
endlocal
