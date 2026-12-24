[CmdletBinding()]
param(
  [string]$Resources,
  [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
# The app's root: this folder in an installed build (src\, runtime\ beside it), else backend\ of a repository checkout.
$AppRoot = if (Test-Path -LiteralPath (Join-Path $Here 'src\start-hx-edit-nam.pyw') -PathType Leaf) { $Here } else { [IO.Path]::GetFullPath((Join-Path $Here '..\..\backend')) }
$RuntimePython = Join-Path $AppRoot 'runtime\python.exe'
$VenvPython = Join-Path $AppRoot '.venv\Scripts\python.exe'
$Python = $null
if (Test-Path -LiteralPath $RuntimePython -PathType Leaf) {
  $Python = $RuntimePython
} elseif (Test-Path -LiteralPath $VenvPython -PathType Leaf) {
  $VenvConfig = Join-Path $AppRoot '.venv\pyvenv.cfg'
  $VenvHome = $null
  if (Test-Path -LiteralPath $VenvConfig -PathType Leaf) {
    $homeLine = Get-Content -LiteralPath $VenvConfig | Where-Object { $_ -match '^\s*home\s*=' } | Select-Object -First 1
    if ($homeLine) { $VenvHome = ($homeLine -replace '^\s*home\s*=\s*', '').Trim() }
  }
  if ($VenvHome -and (Test-Path -LiteralPath (Join-Path $VenvHome 'python.exe') -PathType Leaf)) {
    $Python = $VenvPython
  } else {
    Write-Host 'The installed .venv is tied to a missing Python installation. Run .\setup.ps1 to rebuild it on this computer.' -ForegroundColor Yellow
    exit 1
  }
}
$Launcher = Join-Path $AppRoot 'src\workbench_demo.py'

if (-not (Test-Path -LiteralPath $Python)) {
  Write-Host 'HX Edit Unbound is not set up yet. Run .\setup.ps1 first.' -ForegroundColor Yellow
  exit 1
}

$Arguments = @($Launcher)
if ($Resources) { $Arguments += @('--resources', $Resources) }
if ($NoBrowser) { $Arguments += '--no-browser' }
& $Python @Arguments
exit $LASTEXITCODE