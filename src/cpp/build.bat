@echo off
setlocal
cd /d "%~dp0"

echo [1/2] Checking Visual Studio C++ Compiler (cl.exe)...
where cl >nul 2>nul
if %errorlevel% neq 0 (
    set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
    if exist "%VSWHERE%" (
        for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do (
            set "VSDIR=%%i"
        )
    )
    if defined VSDIR (
        echo Found Visual Studio at "%VSDIR%". Initializing x64 environment...
        call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul
    )
)

where cl >nul 2>nul
if %errorlevel% equ 0 (
    echo [2/2] Compiling circuit_engine.exe with MSVC cl.exe...
    cl /nologo /O2 /std:c++17 /EHsc /utf-8 main.cpp analog_solver.cpp digital_solver.cpp /Fe:circuit_engine.exe
    if %errorlevel% equ 0 (
        del *.obj >nul 2>nul
        echo [SUCCESS] circuit_engine.exe built successfully!
        exit /b 0
    )
)

echo [ERROR] Visual Studio C++ compiler not found. Please run from Developer Command Prompt for VS.
exit /b 1
