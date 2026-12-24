[CmdletBinding()]
param([Parameter(Mandatory = $true)][string]$BasePython)

$ErrorActionPreference = 'Stop'

function Test-NamTrainingPython([string]$PythonPath) {
  if (-not (Test-Path -LiteralPath $PythonPath)) { return $false }
  # Under 'Stop', a failed import's stderr would throw instead of returning $false.
  $previous = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    & $PythonPath -c "import torch, scipy, importlib.util as u; assert u.find_spec('nam')" *> $null
    return $LASTEXITCODE -eq 0
  } finally { $ErrorActionPreference = $previous }
}

$trainerRoot = Join-Path $env:LOCALAPPDATA 'NAMPlugin\Trainer'
$existing = Get-ChildItem -Path $trainerRoot -Directory -Filter 'py*' -ErrorAction SilentlyContinue |
  ForEach-Object { Join-Path $_.FullName 'python.exe' } |
  Where-Object { Test-Path -LiteralPath $_ } | Sort-Object -Descending | Select-Object -First 1
if ($existing -and (Test-NamTrainingPython $existing)) {
  Write-Host "A compatible NAM training Python is already installed: $existing"
  exit 0
}

$trainingRoot = Join-Path $env:LOCALAPPDATA 'HX Edit NAM\Training'
$python = Join-Path $trainingRoot 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
  if (-not (Test-Path -LiteralPath $BasePython)) {
    throw "The application Python was not found: $BasePython"
  }
  & $BasePython -m venv $trainingRoot
  if ($LASTEXITCODE -ne 0) { throw 'Could not create the optional NAM training environment.' }
}

Write-Host 'Installing CPU-compatible NAM training packages. This needs an Internet connection and may take several minutes.'
& $python -m pip install torch scipy neural-amp-modeler
if ($LASTEXITCODE -ne 0) { throw 'NAM training package installation failed.' }
if (-not (Test-NamTrainingPython $python)) { throw 'The installed NAM training environment did not pass its import check.' }

Write-Host "NAM training is ready: $python"