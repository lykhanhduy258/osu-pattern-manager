@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0\.."

echo ============================================================
echo  osu! Pattern Manager - Build script (frontend + PyInstaller onefile)
echo ============================================================

where node >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Node.js is not installed or not on PATH.
  exit /b 1
)

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python is not installed or not on PATH.
  exit /b 1
)

pushd frontend
if not exist node_modules (
  echo [1/4] Installing frontend dependencies ^(npm install^)...
  call npm install
  if errorlevel 1 (
    echo [ERROR] npm install failed.
    popd
    exit /b 1
  )
) else (
  echo [1/4] node_modules present - skipping npm install.
)

echo [2/4] Type-checking frontend ^(tsc --noEmit^)...
call npm run typecheck
if errorlevel 1 (
  echo [ERROR] TypeScript type-check failed.
  popd
  exit /b 1
)

echo [3/4] Building frontend ^(vite build^)...
call npm run build
if errorlevel 1 (
  echo [ERROR] Frontend build failed.
  popd
  exit /b 1
)
popd

echo [4/4] Packaging with PyInstaller ^(onefile^)...
python -m PyInstaller build_exe.spec --noconfirm
if errorlevel 1 (
  echo [ERROR] PyInstaller build failed.
  exit /b 1
)

if not exist "dist\osu_pattern_manager.exe" (
  echo [ERROR] Build finished but dist\osu_pattern_manager.exe was not found.
  exit /b 1
)

for %%F in ("dist\osu_pattern_manager.exe") do set "EXE_SIZE=%%~zF"
echo.
echo [OK] Build complete: %CD%\dist\osu_pattern_manager.exe (%EXE_SIZE% bytes)
echo      Copy this single .exe anywhere; data\ is created next to it on first run.
endlocal
