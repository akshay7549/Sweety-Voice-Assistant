@echo off
cd /d "%~dp0"
if exist "dist\windows\Sweety-Assistant\Sweety-Assistant.exe" (
  start "" "dist\windows\Sweety-Assistant\Sweety-Assistant.exe"
) else if exist "dist\windows\Max-EL-Assistant\Max-EL-Assistant.exe" (
  start "" "dist\windows\Max-EL-Assistant\Max-EL-Assistant.exe"
) else (
  call "%~dp0start-windows.cmd"
)
