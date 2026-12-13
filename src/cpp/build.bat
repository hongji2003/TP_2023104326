@echo off
setlocal
cd /d "%~dp0"

set "EXIT_CODE=1"

echo [1/2] Checking C++17 compiler...
where cl >nul 2>nul
if %errorlevel% equ 0 goto :BUILD_MSVC

set "VSDIR="
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" set "VSWHERE=%ProgramFiles%\Microsoft Visual Studio\Installer\vswhere.exe"

if exist "%VSWHERE%" (
    for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do (
        set "VSDIR=%%i"
    )
)

if not defined VSDIR (
    for %%D in (
        "%ProgramFiles%\Microsoft Visual Studio\2022\Community"
        "%ProgramFiles%\Microsoft Visual Studio\2022\Professional"
        "%ProgramFiles%\Microsoft Visual Studio\2022\Enterprise"
        "%ProgramFiles%\Microsoft Visual Studio\2022\BuildTools"
        "%ProgramFiles(x86)%\Microsoft Visual Studio\2019\Community"
        "%ProgramFiles(x86)%\Microsoft Visual Studio\2019\BuildTools"
    ) do (
        if not defined VSDIR if exist "%%~D\VC\Auxiliary\Build\vcvars64.bat" set "VSDIR=%%~D"
    )
)

if defined VSDIR (
    if exist "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" (
        echo Found Visual Studio at "%VSDIR%".
        echo Initializing x64 build environment...
        call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul
    )
)

where cl >nul 2>nul
if %errorlevel% equ 0 goto :BUILD_MSVC

where g++ >nul 2>nul
if %errorlevel% equ 0 goto :BUILD_GPP

echo [ERROR] No C++17 compiler found ^(Visual Studio cl.exe or MinGW g++^).
echo         Please install Visual Studio C++ Tools or MinGW g++,
echo         or run this script from Developer Command Prompt for VS 2022.
goto :DONE

:BUILD_MSVC
echo [2/2] Compiling circuit_engine.exe with MSVC cl.exe...
cl /nologo /O2 /std:c++17 /EHsc /utf-8 main.cpp analog_solver.cpp digital_solver.cpp /Fe:circuit_engine.exe
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] MSVC build failed. If the simulator GUI is running, close it and try again.
    goto :DONE
)
del /q *.obj >nul 2>nul
echo.
echo [SUCCESS] circuit_engine.exe built successfully!
echo           Next step: run "py app.py" in src\python
set "EXIT_CODE=0"
goto :DONE

:BUILD_GPP
echo [2/2] Compiling circuit_engine.exe with MinGW g++...
g++ -O2 -std=c++17 main.cpp analog_solver.cpp digital_solver.cpp -o circuit_engine.exe
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] g++ build failed. If the simulator GUI is running, close it and try again.
    goto :DONE
)
echo.
echo [SUCCESS] circuit_engine.exe built successfully!
echo           Next step: run "py app.py" in src\python
set "EXIT_CODE=0"
goto :DONE

:DONE
echo.
setlocal enabledelayedexpansion
echo !cmdcmdline! | find /i "/c" >nul
if %errorlevel% equ 0 pause
exit /b %EXIT_CODE%