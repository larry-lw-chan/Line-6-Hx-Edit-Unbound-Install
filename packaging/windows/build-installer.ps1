[CmdletBinding()] 
param([switch]$NoPackage)

$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
# The app's root: this folder in an installed build (src\, runtime\ beside it), else backend\ of a repository checkout.
$AppRoot = if (Test-Path -LiteralPath (Join-Path $Here 'src\start-hx-edit-nam.pyw') -PathType Leaf) { $Here } else { [IO.Path]::GetFullPath((Join-Path $Here '..\..\backend')) }
$Seven = 'C:\Program Files\7-Zip\7z.exe'
$Sfx = 'C:\Program Files\7-Zip\7z.sfx'
$Output = Join-Path $Here 'HX-Edit-Unbound-Setup.exe'
$Temp = Join-Path $env:TEMP ('hx-edit-unbound-installer-' + [Guid]::NewGuid().ToString('N'))
$Payload = Join-Path $Temp 'payload'
New-Item -ItemType Directory -Force -Path $Payload | Out-Null

foreach ($name in @('start.ps1','demo-workbench.ps1','setup.ps1','README.md','HX-Edit-Unbound.exe')) {
  $source = Join-Path $Here $name
  if (Test-Path -LiteralPath $source) { Copy-Item -LiteralPath $source -Destination $Payload -Force }
}

# Never ship a developer virtual environment: Windows venv launchers bind to the creator's Python path.
$sources = @{
  'src' = Join-Path $AppRoot 'src'
  'platform' = Join-Path $AppRoot 'platform'          # (the C# sources and NamLibrary.exe, beside src\)
  'helix-lt-nam' = Join-Path (Split-Path -Parent $AppRoot) 'helix-lt-nam'
  'hx-unbound-floor' = Join-Path (Split-Path -Parent $AppRoot) 'hx-unbound-floor'
}
foreach ($name in $sources.Keys) {
  $source = $sources[$name]
  if (Test-Path -LiteralPath $source) {
    Copy-Item -LiteralPath $source -Destination (Join-Path $Payload $name) -Recurse -Force
  }
}

Copy-Item -LiteralPath (Join-Path $Here 'installer.cmd') -Destination $Temp -Force
Copy-Item -LiteralPath (Join-Path $Here 'uninstall.cmd') -Destination $Payload -Force

$archive = Join-Path $Temp 'payload.7z'
& $Seven a -t7z -mx=5 -mmt=on $archive (Join-Path $Temp 'installer.cmd') $Payload > $null
if ($LASTEXITCODE -ne 0) { throw '7-Zip failed to create the payload archive.' }

$config = Join-Path $Here 'installer-config.txt'
$stream = [IO.File]::Create($Output)
try {
  foreach ($path in @($Sfx,$config,$archive)) {
    $data = [IO.File]::ReadAllBytes($path)
    $stream.Write($data,0,$data.Length)
  }
} finally {
  $stream.Dispose()
}

Remove-Item -LiteralPath $Temp -Recurse -Force -ErrorAction SilentlyContinue

Get-Item -LiteralPath $Output | Select-Object FullName,Length,LastWriteTime
