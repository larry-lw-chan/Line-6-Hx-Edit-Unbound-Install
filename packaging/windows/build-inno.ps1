[CmdletBinding()]
param(
  [string]$Compiler = '',
  [string]$Python = '',
  [string]$OutputDirectory = ''
)

$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
# The app's root: this folder in an installed build (src\, runtime\ beside it), else backend\ of a repository checkout.
$AppRoot = if (Test-Path -LiteralPath (Join-Path $Here 'src\start-hx-edit-nam.pyw') -PathType Leaf) { $Here } else { [IO.Path]::GetFullPath((Join-Path $Here '..\..\backend')) }
if (-not $Python) { $Python = Join-Path $AppRoot '.venv\Scripts\python.exe' }
if (-not (Test-Path -LiteralPath $Python)) { throw 'Create the development environment with setup.ps1 first, or specify -Python.' }
if (-not $Compiler) {
  $command = Get-Command ISCC.exe -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -First 1

  if ($command) {
    $Compiler = $command.Source
  } else {
    $Compiler = @(
      (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
      if (${env:ProgramFiles(x86)}) {
        Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
      }
      if ($env:ProgramFiles) {
        Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'
      }
    ) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
      Select-Object -First 1
  }
}

if (-not $Compiler -or -not (Test-Path -LiteralPath $Compiler -PathType Leaf)) {
  throw 'ISCC.exe introuvable. Installez Inno Setup 6 dans cette VM ou indiquez son chemin avec -Compiler.'
}
$PythonBase = & $Python -c 'import sys; print(sys.base_prefix)'
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $PythonBase 'Lib\os.py'))) {
  throw 'Cannot find the base Python installation used by the development environment.'
}
$PythonSitePackages = & $Python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])"
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $PythonSitePackages)) {
  throw 'Cannot find the Python dependencies used by the development environment.'
}
& $Python -c 'import frida, msgpack, numpy, PIL, sounddevice, soundfile, usb, libusb_package'
if ($LASTEXITCODE -ne 0) { throw 'The development environment is missing application dependencies.' }

# Inno copies the base CPython distribution into {app}\runtime and only its installed packages.
# A .pth file containing a drive-absolute path would make that runtime non-relocatable, so reject it.
$pthFiles = Get-ChildItem -LiteralPath $PythonSitePackages -Filter '*.pth' -File -Recurse -ErrorAction SilentlyContinue
foreach ($pth in $pthFiles) {
  $content = Get-Content -LiteralPath $pth.FullName -Raw
  if ($content -match '(?im)^\s*[A-Z]:[\\/]') {
    throw "Non-relocatable absolute path found in site-packages file: $($pth.FullName). Remove/fix that package path and rebuild."
  }
}

$work = Join-Path $env:TEMP ('hx-inno-launcher-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
try {
  $launcher = Join-Path $work 'HX-Edit-Unbound.exe'
  $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
  & $csc /nologo /target:winexe /platform:x64 "/win32icon:$(Join-Path $Here 'HX-Edit-Unbound.ico')" "/out:$launcher" (Join-Path $AppRoot 'platform\windows\HX-Edit-Unbound-Launcher.cs')
  if ($LASTEXITCODE -ne 0) { throw 'Failed to build the launcher.' }
  # Only the portable base runtime and packages are compile-time inputs; do not pass/copy .venv.
  $arguments = @("/DPythonBase=$PythonBase", "/DPythonSitePackages=$PythonSitePackages", "/DLauncherPath=$launcher")
  if ($OutputDirectory) { $arguments += "/O$OutputDirectory" }
  $arguments += (Join-Path $Here 'HX-Edit-Unbound.iss')
  & $Compiler @arguments
  if ($LASTEXITCODE -ne 0) { throw 'Inno Setup compilation failed.' }
} finally {
  Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}