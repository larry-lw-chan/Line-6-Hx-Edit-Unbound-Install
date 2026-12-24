<#
.SYNOPSIS
  Starts HX Edit Unbound for the real Floor/Helix hardware (run .\setup.ps1 once before).

.PARAMETER Demo
  Open the separate offline Workbench demo instead of HX Edit and the hardware.

.PARAMETER DryRun
  Only show the command that would start it; nothing is started.

.PARAMETER ToneKey
  Open the TONE3000 Publishable Key manager without starting HX Edit. Run this again any time, even after HX Edit closes.

.PARAMETER Safe
  Start the conservative Floor profile without experimental navigation hooks.

.PARAMETER FullUnbound
  Alias for the full Unbound profile (already the default).

.EXAMPLE
  .\start.ps1
.EXAMPLE
  .\start.ps1 -Demo
.EXAMPLE
  .\start.ps1 -FullUnbound
.EXAMPLE
  .\start.ps1 -ToneKey
.EXAMPLE
  .\start.ps1 -Safe
.EXAMPLE
  .\start.ps1 -DryRun
#>
[CmdletBinding()]
param([switch]$Demo, [switch]$DryRun, [switch]$Safe, [switch]$FullUnbound, [switch]$Unbound, [switch]$ToneKey)

$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
# The app's root: this folder in an installed build (src\, runtime\ beside it), else backend\ of a repository checkout.
$AppRoot = if (Test-Path -LiteralPath (Join-Path $Here 'src\start-hx-edit-nam.pyw') -PathType Leaf) { $Here } else { [IO.Path]::GetFullPath((Join-Path $Here '..\..\backend')) }

# This manager belongs to the persistent launcher, not the TONE3000 window, so it remains reachable after the
# application closes. Use the same LocalAppData file and environment-variable precedence as setup.ps1/app code.
if ($ToneKey) {
  $SettingsFolder = Join-Path $env:LOCALAPPDATA 'HX Edit NAM'
  $KeyFile = Join-Path $SettingsFolder 'tone3000-publishable-key'
  $EnvironmentKey = ([string]$env:T3K_PUBLISHABLE_KEY).Trim()
  if ($EnvironmentKey) {
    Write-Host 'T3K_PUBLISHABLE_KEY is set and takes precedence over the saved key.' -ForegroundColor Yellow
  }
  if (Test-Path -LiteralPath $KeyFile) { Write-Host 'A saved key exists (its value is never displayed).' }
  else { Write-Host 'No key is currently saved.' }
  Write-Host 'Enter a Publishable Key beginning with t3k_pub_ to save/update it.'
  Write-Host 'Press Enter to leave the saved value unchanged, or type DELETE to remove it.'
  $secure = Read-Host 'TONE3000 key' -AsSecureString
  $pointer = [IntPtr]::Zero
  $entered = ''
  try {
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    $entered = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    if ($entered -ceq 'DELETE') {
      Remove-Item -LiteralPath $KeyFile -Force -ErrorAction SilentlyContinue
      Write-Host 'Saved TONE3000 key removed. An environment key, if set, still takes precedence.'
      exit 0
    }
    if (-not $entered) {
      Write-Host 'No changes made.'
      exit 0
    }
    if ($entered -notmatch '^t3k_pub_\S+$') {
      Write-Host 'Not saved: enter only a Publishable Key beginning with t3k_pub_. Secret Keys are not accepted.' -ForegroundColor Yellow
      exit 1
    }
    New-Item -ItemType Directory -Force -Path $SettingsFolder | Out-Null
    [IO.File]::WriteAllText($KeyFile, $entered, (New-Object Text.UTF8Encoding $false))
    Write-Host 'TONE3000 Publishable Key saved locally. Its value is not displayed.'
    if ($EnvironmentKey) { Write-Host 'Note: T3K_PUBLISHABLE_KEY still takes precedence over the saved key.' -ForegroundColor Yellow }
    exit 0
  } finally {
    if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
    if ($secure) { $secure.Dispose() }
    $entered = $null
  }
}
if ($Demo) {
  $DemoLauncher = Join-Path $Here 'demo-workbench.ps1'
  if ($DryRun) {
    Write-Host "Would start demo: `"$DemoLauncher`""
    exit 0
  }
  & $DemoLauncher
  exit $LASTEXITCODE
}

$RuntimePythonw = Join-Path $AppRoot 'runtime\pythonw.exe'
$VenvPythonw = Join-Path $AppRoot '.venv\Scripts\pythonw.exe'
$Pythonw = $null
if (Test-Path -LiteralPath $RuntimePythonw -PathType Leaf) {
  # Installed builds use the self-contained, relocatable runtime; never prefer a copied project venv.
  $Pythonw = $RuntimePythonw
} elseif (Test-Path -LiteralPath $VenvPythonw -PathType Leaf) {
  # Windows venv launchers embed their base-Python location in pyvenv.cfg. Do not execute a launcher
  # whose original interpreter (often in the developer's user profile) is missing on this computer.
  $VenvConfig = Join-Path $AppRoot '.venv\pyvenv.cfg'
  $VenvHome = $null
  if (Test-Path -LiteralPath $VenvConfig -PathType Leaf) {
    $homeLine = Get-Content -LiteralPath $VenvConfig | Where-Object { $_ -match '^\s*home\s*=' } | Select-Object -First 1
    if ($homeLine) { $VenvHome = ($homeLine -replace '^\s*home\s*=\s*', '').Trim() }
  }
  if ($VenvHome -and (Test-Path -LiteralPath (Join-Path $VenvHome 'pythonw.exe') -PathType Leaf)) {
    $Pythonw = $VenvPythonw
  } else {
    Write-Host 'The installed .venv is tied to a missing Python installation. Run .\setup.ps1 to rebuild it on this computer.' -ForegroundColor Yellow
    exit 1
  }
}
$Launcher = Join-Path $AppRoot 'src\start-hx-edit-nam.pyw'
if ($Safe -and ($FullUnbound -or $Unbound)) { throw 'Choose one launch profile.' }
$HardwareArguments = if ($Safe) { @('--floor-reference') } else { @('--unbound') }
$Arguments = @("`"$Launcher`"") + $HardwareArguments

if (-not (Test-Path -LiteralPath $Pythonw)) {
  Write-Host 'HX Edit Unbound is not set up yet. Run .\setup.ps1 first.' -ForegroundColor Yellow
  exit 1
}
if ($DryRun) {
  Write-Host "Would start: `"$Pythonw`" $($Arguments -join ' ')"
  exit 0
}
$open = Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -in @('HX Edit', 'HX Edit NAM') }
if ($open) {
  Write-Host 'HX Edit is open. Close it, then run .\start.ps1 again.' -ForegroundColor Yellow
  exit 1
}

# Started without a console window; what it writes to its error output is kept, to show it if it stops at once.
$errors = Join-Path $env:TEMP 'hx-edit-unbound-start.txt'
$process = Start-Process -FilePath $Pythonw -ArgumentList $Arguments -WorkingDirectory $AppRoot -PassThru `
  -RedirectStandardError $errors
Write-Host 'Starting HX Edit Unbound...'
if (-not $process.WaitForExit(8000)) {
  Write-Host 'HX Edit Unbound is starting (HX Edit opens in a moment).'
  exit 0
}
if ($process.ExitCode -eq 0) { exit 0 }
Write-Host "HX Edit Unbound stopped at once (exit code $($process.ExitCode))." -ForegroundColor Yellow
if ((Test-Path -LiteralPath $errors) -and (Get-Item -LiteralPath $errors).Length -gt 0) {
  Get-Content -LiteralPath $errors -Tail 20 | ForEach-Object { Write-Host "  $_" }
}
exit 1
