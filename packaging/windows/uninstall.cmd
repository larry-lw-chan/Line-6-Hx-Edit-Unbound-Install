@echo off
setlocal
set "TARGET=%LOCALAPPDATA%\HX Edit Unbound"

if exist "%TARGET%" rmdir /s /q "%TARGET%" 2>nul

set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS%" set "PS=powershell.exe"

"%PS%" -NoProfile -ExecutionPolicy Bypass -Command "$name='HX Edit Unbound';$start=[Environment]::GetFolderPath('StartMenu');$desktop=[Environment]::GetFolderPath('Desktop');Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path (Join-Path $start 'Programs') ($name+'.lnk')),(Join-Path $desktop ($name+'.lnk'));Remove-Item -Recurse -Force -ErrorAction SilentlyContinue 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\HX Edit Unbound'"

endlocal
exit /b 0
