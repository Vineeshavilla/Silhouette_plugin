@echo off
:: ============================================================
:: build.bat — Finds MSBuild automatically (works with
:: VS 2019, VS 2022, BuildTools) and compiles Release x64.
:: Run setup.bat first if this is a fresh machine.
:: ============================================================

setlocal
set "PROJ_DIR=%~dp0"
set "VCXPROJ=%PROJ_DIR%MyTest.vcxproj"
set "MSBUILD="

echo ============================================================
echo  MyTest OFX Plugin — Build
echo ============================================================
echo.

:: Check OFX headers exist
if not exist "%PROJ_DIR%openfx\include\ofxCore.h" (
    echo [ERROR] OpenFX SDK headers not found.
    echo         Please run setup.bat first, then run build.bat again.
    echo.
    pause
    exit /b 1
)

echo [1/2] Locating MSBuild...

:: Try vswhere to find any VS installation
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"

if exist "%VSWHERE%" (
    for /f "usebackq tokens=*" %%i in (
        `"%VSWHERE%" -latest -requires Microsoft.Component.MSBuild -find MSBuild\**\Bin\MSBuild.exe`
    ) do (
        set "MSBUILD=%%i"
        goto :found_msbuild
    )
)

:: Fallback: search known VS install locations
for %%Y in (2022 2019) do (
    for %%E in (Enterprise Professional Community BuildTools) do (
        if exist "%ProgramFiles(x86)%\Microsoft Visual Studio\%%Y\%%E\MSBuild\Current\Bin\MSBuild.exe" (
            set "MSBUILD=%ProgramFiles(x86)%\Microsoft Visual Studio\%%Y\%%E\MSBuild\Current\Bin\MSBuild.exe"
            goto :found_msbuild
        )
        if exist "%ProgramFiles%\Microsoft Visual Studio\%%Y\%%E\MSBuild\Current\Bin\MSBuild.exe" (
            set "MSBUILD=%ProgramFiles%\Microsoft Visual Studio\%%Y\%%E\MSBuild\Current\Bin\MSBuild.exe"
            goto :found_msbuild
        )
    )
)

echo [ERROR] MSBuild not found. Please install one of:
echo   - Visual Studio 2019 or 2022 (any edition) with C++ Desktop workload
echo   - Visual Studio Build Tools 2019 or 2022
echo.
echo   Download: https://visualstudio.microsoft.com/downloads/
pause
exit /b 1

:found_msbuild
echo [OK] Found MSBuild:
echo      %MSBUILD%
echo.
echo [2/2] Building Release x64...
echo.

"%MSBUILD%" "%VCXPROJ%" /p:Configuration=Release /p:Platform=x64 /t:Rebuild /v:minimal

if errorlevel 1 (
    echo.
    echo [ERROR] Build failed. Check the errors above.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  Build successful!
echo  Output: %PROJ_DIR%Release\MyTest.ofx
echo.
echo  Next step: run install.bat as Administrator
echo ============================================================
echo.
pause
endlocal
