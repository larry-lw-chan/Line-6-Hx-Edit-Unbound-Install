@echo off
setlocal EnableExtensions
set "TARGET=%LOCALAPPDATA%\HX Edit Unbound"
set "SOURCE=%~dp0"

if exist "%TARGET%" (
  echo Removing the previous local installation...
  rmdir /s /q "%TARGET%" 2>nul
)
mkdir "%TARGET%" >nul 2>nul

robocopy "%SOURCE%payload" "%TARGET%" /E /NFL /NDL /NJH /NJS /NP
if errorlevel 8 (
  echo Installation failed while copying files.
  pause
  exit /b 1
)

set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS%" set "PS=powershell.exe"

"%PS%" -NoProfile -ExecutionPolicy Bypass -Command "$target='%TARGET%';$name='HX Edit Unbound';$exe=Join-Path $target 'HX-Edit-Unbound.exe';$shell=New-Object -ComObject WScript.Shell;$start=[Environment]::GetFolderPath('StartMenu');$desktop=[Environment]::GetFolderPath('Desktop');foreach($folder in @((Join-Path $start 'Programs'),$desktop)){ $shortcut=$shell.CreateShortcut((Join-Path $folder ($name+'.lnk'))); $shortcut.TargetPath=$exe;$shortcut.WorkingDirectory=$target;$shortcut.Description='HX Edit Unbound editor';$shortcut.Save() }; $root='HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\HX Edit Unbound';New-Item -Force -Path $root|Out-Null;Set-ItemProperty -Path $root -Name 'DisplayName' -Value $name;Set-ItemProperty -Path $root -Name 'DisplayIcon' -Value $exe;Set-ItemProperty -Path $root -Name 'UninstallString' -Value ('cmd.exe /d /c ""'+(Join-Path $target 'uninstall.cmd')+'""');Set-ItemProperty -Path $root -Name 'InstallLocation' -Value $target"

if exist "%TARGET%\HX-Edit-Unbound.exe" (
  echo HX Edit Unbound was installed in:
  echo   %TARGET%
  start "" "%TARGET%\HX-Edit-Unbound.exe"
) else (
  echo Installation completed, but the launcher was not found.
)

endlocal
exit /b 0
