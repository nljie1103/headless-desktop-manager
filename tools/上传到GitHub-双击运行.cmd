@echo off
setlocal EnableExtensions
set "HDM_ZIP=%USERPROFILE%\Downloads\headless-desktop-manager-v5.6.15.zip"
set "HDM_EXTRACT=%TEMP%\hdm-upload-v5.6.15"
if not exist "%HDM_ZIP%" (
  echo ERROR: Download headless-desktop-manager-v5.6.15.zip into your Downloads folder.
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath (Join-Path $env:USERPROFILE 'Downloads\headless-desktop-manager-v5.6.15.zip') -DestinationPath (Join-Path $env:TEMP 'hdm-upload-v5.6.15') -Force"
if errorlevel 1 exit /b 1
powershell -NoProfile -ExecutionPolicy Bypass -File "%HDM_EXTRACT%\headless-desktop-manager\tools\publish-windows.ps1"
exit /b %ERRORLEVEL%
