<#
.SYNOPSIS
  Sets up HX Edit Unbound on this PC, once. Safe to run again: it skips what is already done.

.DESCRIPTION
  Checks Windows (64-bit), the official HX Edit 3.82, Python 3.10+ (64-bit) and Git; puts the converter
  (andreidevs/helix-lt-nam, a fixed commit) in the repository's lib folder; makes its Python environment (.venv) with the
  packages the editor needs; offers the sharper gear pictures; asks once for your TONE3000 Publishable Key.
  HX Edit itself is never copied or changed here: each launch makes its own copy from your install.

.PARAMETER Art
  yes / no: download the art pack without asking. Default: ask.
.PARAMETER ArtTag
  The release the art pack comes from. Default: gear-art-2026-11-22.
.PARAMETER Key
  Your TONE3000 Publishable Key (starts with t3k_pub_), saved without asking. "skip" leaves it out. Default: ask.

.EXAMPLE
  .\setup.ps1
.EXAMPLE
  .\setup.ps1 -Art no -Key skip
#>
[CmdletBinding()]
param(
  [ValidateSet('ask', 'yes', 'no')][string]$Art = 'ask',
  [string]$ArtTag = 'gear-art-2026-11-22',
  [string]$Key = ''
)

# (each step checks its own outcome: with 'Stop', Windows PowerShell 5.1 turns anything a program writes to its error
# output into a failure, even when it is redirected and the program succeeds)
$ErrorActionPreference = 'Continue'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
# The app's root: this folder in an installed build (src\, runtime\ beside it), else backend\ of a repository checkout.
$AppRoot = if (Test-Path -LiteralPath (Join-Path $Here 'src\start-hx-edit-nam.pyw') -PathType Leaf) { $Here } else { [IO.Path]::GetFullPath((Join-Path $Here '..\..\backend')) }
$HxEditHash = 'f7faac4996164f9039c9ae3ca8d85cd135c5bceae8a511c8921a1244046cab66'   # HX Edit 3.82 (src\nam_catalog.py)
$ConverterRepo = 'https://github.com/andreidevs/helix-lt-nam.git'
$ConverterCommit = 'c94834768546393420692794fdbb27c9cc31d718'
$Packages = @('frida==17.5.2', 'msgpack==1.2.4', 'numpy', 'pillow==13.0.0', 'sounddevice==0.5.6', 'soundfile==0.14.0',
              'pyusb==1.3.1', 'libusb-package==1.0.30.1')
$FloorToolsRepo = 'https://github.com/Suddl3/hx-unbound-floor.git'   # Send to Floor's tools (helix-floor/floor/auto)
$ArtRepo = 'https://github.com/Suddl3/hx-edit-unbound'
$ArtPacks = @('helix-gear-art', 'nam-gear-art', 'focus-backgrounds')
$ArtFolders = @('helix-gear-art\full', 'nam-gear-art\full', 'focus-backgrounds\sources')
$SettingsFolder = Join-Path $env:LOCALAPPDATA 'HX Edit NAM'
$KeyFile = Join-Path $SettingsFolder 'tone3000-publishable-key'

function Say([string]$text) { Write-Host $text }
function Done([string]$text) { Write-Host "  OK  $text" -ForegroundColor Green }
function Skip([string]$text) { Write-Host "  --  $text" -ForegroundColor DarkGray }
function Stop-Setup([string]$text) {
  Write-Host ''
  Write-Host $text -ForegroundColor Yellow
  Write-Host 'Nothing else was changed. Run .\setup.ps1 again once that is done.'
  exit 1
}
function Ask-YesNo([string]$question) {
  $answer = Read-Host "$question [y/N]"
  return $answer -match '^(y|yes)$'
}

Say 'Setting up HX Edit Unbound'
Say ''

# 1. Windows, 64-bit
if (-not [Environment]::Is64BitOperatingSystem) {
  Stop-Setup 'HX Edit Unbound needs 64-bit Windows 10 or 11.'
}
Done 'Windows is 64-bit'

# 2. The official HX Edit 3.82, in its default folder (or HX_EDIT_SOURCE_DIRECTORY)
$ProgramFiles86 = ${env:ProgramFiles(x86)}
if (-not $ProgramFiles86) { $ProgramFiles86 = 'C:\Program Files (x86)' }
$HxEditFolder = Join-Path $ProgramFiles86 'Line6\HX Edit'
if ($env:HX_EDIT_SOURCE_DIRECTORY) { $HxEditFolder = $env:HX_EDIT_SOURCE_DIRECTORY }
$HxEditExe = Join-Path $HxEditFolder 'HX Edit.exe'
if (-not (Test-Path -LiteralPath $HxEditExe)) {
  Stop-Setup ("HX Edit was not found in $HxEditFolder. Install the official Line 6 HX Edit 3.82 " +
              '(line6.com/software) in its default folder, then run setup again.')
}
$found = (Get-FileHash -Algorithm SHA256 -LiteralPath $HxEditExe).Hash.ToLowerInvariant()
if ($found -ne $HxEditHash) {
  Stop-Setup ("The HX Edit in $HxEditFolder is not version 3.82. HX Edit Unbound works only with HX Edit 3.82: " +
              'install that version from line6.com/software, then run setup again.')
}
Done "HX Edit 3.82 found in $HxEditFolder"

# 3. Python 3.10 or newer, 64-bit, through the Python launcher "py"
$py = Get-Command py -ErrorAction SilentlyContinue
if (-not $py) {
  Stop-Setup ('Python was not found. Install Python 3.10 or newer (64-bit) from https://www.python.org/downloads/windows/ ' +
              '(keep "py launcher" ticked), then close/reopen PowerShell and run setup again.')
}
# Prefer Python 3.13 for the broadest wheel compatibility; try 3.14 next, then supported older versions.
# Keeping the exact launcher selector also ensures the .venv is recreated against this interpreter.
$PythonSpec = $null
$PythonInfo = $null
foreach ($candidate in @('3.13', '3.14', '3.12', '3.11', '3.10')) {
  $info = & py ("-" + $candidate) -c "import struct, sys; print('%d.%d %d' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P') * 8))" 2>$null
  if ($LASTEXITCODE -eq 0 -and $info) {
    $line = ($info | Select-Object -Last 1).Trim()
    $parts = $line.Split(' ')
    if ($parts.Count -eq 2 -and $parts[0] -eq $candidate -and $parts[1] -eq '64') {
      $PythonSpec = "-" + $candidate
      $PythonInfo = $line
      break
    }
  }
}
if (-not $PythonSpec) {
  Stop-Setup ('No supported 64-bit Python 3.10+ was found through the Python launcher. Install Python 3.13 (recommended) ' +
              'from https://www.python.org/downloads/windows/, keeping "py launcher" ticked, then run setup again.')
}
$PythonVersion = ($PythonInfo -split ' ')[0]
$PythonBase = & py $PythonSpec -c "import os, sys; print(os.path.normcase(os.path.realpath(sys.base_prefix)))" 2>$null
if ($LASTEXITCODE -ne 0 -or -not $PythonBase) {
  Stop-Setup "Python $PythonVersion could not report its installation path. Repair or reinstall Python, then run setup again."
}
$PythonBase = ($PythonBase | Select-Object -Last 1).Trim()
Done "Python $PythonVersion (64-bit) via py $PythonSpec"

# 4. Git
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
  Stop-Setup 'Git was not found. Install Git from https://git-scm.com/download/win, then run setup again.'
}
Done 'Git found'

# 5. The converter: andreidevs/helix-lt-nam in the repository's lib folder, at the commit this editor is made for
$LibDir = Join-Path (Split-Path -Parent $AppRoot) 'lib'
New-Item -ItemType Directory -Force -Path $LibDir | Out-Null
$Converter = Join-Path $LibDir 'helix-lt-nam'
if (Test-Path -LiteralPath (Join-Path $Converter '.git')) {
  $at = (& git -C $Converter rev-parse HEAD 2>$null)
  if ($at -eq $ConverterCommit) { Skip "The converter is already there ($Converter, commit $($at.Substring(0, 7)))" }
  else {
    Skip ("The converter is already there ($Converter) on commit $at; left as it is. " +
          "This editor is made for commit $($ConverterCommit.Substring(0, 7)).")
  }
} elseif (Test-Path -LiteralPath $Converter) {
  Stop-Setup "There is a folder $Converter that is not a Git checkout. Move it away, then run setup again."
} else {
  Say "  ..  Getting the converter (helix-lt-nam) into $Converter"
  & git clone --quiet $ConverterRepo $Converter
  if ($LASTEXITCODE -ne 0) { Stop-Setup 'Getting helix-lt-nam from GitHub failed. Check the internet connection.' }
  & git -C $Converter -c advice.detachedHead=false checkout --quiet $ConverterCommit
  if ($LASTEXITCODE -ne 0) { Stop-Setup "helix-lt-nam has no commit $ConverterCommit." }
  Done "The converter is in $Converter (commit $($ConverterCommit.Substring(0, 7)))"
}

# 5b. The Floor tools: Suddl3/hx-unbound-floor in the repository's lib folder (Send to Floor; floor_send.py finds it there)
$FloorTools = Join-Path $LibDir 'hx-unbound-floor'
# (the contract this editor's send and look files need: helix-floor/floor/store_input.py CONTRACT, src/floor_send.py
# TOOLS_CONTRACT; tools from before it would send no capture pictures, so an existing checkout is brought up to date)
$FloorToolsContract = 2
function Get-FloorToolsContract {
  $file = Join-Path $FloorTools 'helix-floor\floor\store_input.py'
  if (-not (Test-Path -LiteralPath $file)) { return 0 }
  $found = Select-String -LiteralPath $file -Pattern '^CONTRACT = (\d+)' | Select-Object -First 1
  if ($found) { return [int]$found.Matches[0].Groups[1].Value }
  return 0
}
if ((Test-Path -LiteralPath (Join-Path $FloorTools 'helix-floor\floor\auto\floor_look.py')) -and
    (Get-FloorToolsContract) -ge $FloorToolsContract) {
  Skip "The Floor tools are already there ($FloorTools)"
} elseif (Test-Path -LiteralPath (Join-Path $FloorTools '.git')) {
  Say "  ..  Updating the Floor tools in $FloorTools"
  & git -C $FloorTools pull --quiet --ff-only
  if ($LASTEXITCODE -ne 0 -or (Get-FloorToolsContract) -lt $FloorToolsContract) {
    Say "  !!  Could not update $FloorTools; Send to Floor needs the Floor tools from hx-unbound-floor main (contract $FloorToolsContract or later)."
  }
  else { Done "The Floor tools are up to date ($FloorTools)" }
} elseif (Test-Path -LiteralPath $FloorTools) {
  Say "  !!  There is a folder $FloorTools that is not a Git checkout; Send to Floor will not find its tools there."
} else {
  Say "  ..  Getting the Floor tools (hx-unbound-floor) into $FloorTools"
  & git clone --quiet --depth 1 $FloorToolsRepo $FloorTools
  if ($LASTEXITCODE -ne 0) { Say '  !!  Getting hx-unbound-floor failed: Send to Floor will not work until setup runs again.' }
  else { Done "The Floor tools are in $FloorTools" }
}

# 6. The Python environment (.venv) and its packages
$Venv = Join-Path $AppRoot '.venv'
$VenvPython = Join-Path $Venv 'Scripts\python.exe'

# Only ever remove the exact .venv directory directly under the app's folder. Refuse files,
# junctions/symlinks, or any path that does not resolve as a child of $AppRoot.
function Assert-SafeProjectVenv([string]$path) {
  $rootPath = [IO.Path]::GetFullPath($AppRoot).TrimEnd('\')
  $root = $rootPath + '\'
  $full = [IO.Path]::GetFullPath($path)
  $parent = [IO.Path]::GetDirectoryName($full)
  if (-not $full.StartsWith($root, [StringComparison]::OrdinalIgnoreCase) -or
      -not $parent.Equals($rootPath, [StringComparison]::OrdinalIgnoreCase) -or
      [IO.Path]::GetFileName($full) -ne '.venv') {
    Stop-Setup "Refusing to modify an unexpected virtual-environment path: $full"
  }
  if (Test-Path -LiteralPath $full) {
    $item = Get-Item -LiteralPath $full -Force -ErrorAction SilentlyContinue
    if (-not $item -or -not $item.PSIsContainer -or
        (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)) {
      Stop-Setup "The project .venv path is not a normal folder (or is a link): $full. Move it aside manually, then run setup again."
    }
  }
}

function Test-ProjectVenv([string]$pythonPath) {
  if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) { return $false }
  $probe = "import os, sys; print('|'.join((os.path.normcase(os.path.realpath(sys.prefix)), os.path.normcase(os.path.realpath(sys.base_prefix)), '%d.%d' % sys.version_info[:2], str(__import__('struct').calcsize('P') * 8))))"
  $result = & $pythonPath -c $probe 2>$null
  if ($LASTEXITCODE -ne 0 -or -not $result) { return $false }
  $fields = ($result | Select-Object -Last 1).Trim().Split('|')
  if ($fields.Count -ne 4) { return $false }
  $venvRoot = [IO.Path]::GetFullPath($Venv).TrimEnd('\')
  $reportedPrefix = [IO.Path]::GetFullPath($fields[0]).TrimEnd('\')
  $reportedBase = [IO.Path]::GetFullPath($fields[1]).TrimEnd('\')
  $expectedBase = [IO.Path]::GetFullPath($PythonBase).TrimEnd('\')
  return ($reportedPrefix.Equals($venvRoot, [StringComparison]::OrdinalIgnoreCase) -and
          $reportedBase.Equals($expectedBase, [StringComparison]::OrdinalIgnoreCase) -and
          $fields[2] -eq $PythonVersion -and $fields[3] -eq '64' -and
          (Test-Path -LiteralPath $reportedBase -PathType Container))
}

Assert-SafeProjectVenv $Venv
$rebuildVenv = $false
if (Test-Path -LiteralPath $Venv) {
  if (Test-ProjectVenv $VenvPython) {
    Skip "The .venv is valid and uses Python $PythonVersion"
  } else {
    Say '  ..  The existing .venv is broken or points to a different/missing Python installation.'
    $rebuildVenv = $true
  }
} else {
  $rebuildVenv = $true
}
if ($rebuildVenv) {
  if (Test-Path -LiteralPath $Venv) {
    # Repeat the safety check immediately before deletion; never delete the project or a linked folder.
    Assert-SafeProjectVenv $Venv
    Say '  ..  Replacing only the project .venv folder'
    Remove-Item -LiteralPath $Venv -Recurse -Force -ErrorAction Stop
  }
  Say "  ..  Making the Python environment (.venv) with Python $PythonVersion"
  & py $PythonSpec -m venv $Venv
  if ($LASTEXITCODE -ne 0 -or -not (Test-ProjectVenv $VenvPython)) {
    Stop-Setup "Python could not make a working .venv with Python $PythonVersion. Check that installation, then run setup again."
  }
  Done 'Python environment created'
}

& $VenvPython -c "import frida, msgpack, numpy, PIL, sounddevice, soundfile, usb, libusb_package; assert frida.__version__ == '17.5.2'" 2>$null
if ($LASTEXITCODE -eq 0) { Skip 'The Python packages are already installed' }
else {
  Say '  ..  Installing the Python packages (a minute or two)'
  & $VenvPython -m pip install --quiet --disable-pip-version-check @Packages
  if ($LASTEXITCODE -ne 0) {
    Stop-Setup "Installing the Python packages failed for Python $PythonVersion. Check internet access and package support for this Python version, then run setup again."
  }
  Done 'Python packages installed'
}

# 7. The art pack (optional: without it the Workbench uses the smaller pictures that come with the editor)
$ArtRoot = Join-Path $AppRoot 'art'
$haveArt = $true
foreach ($folder in $ArtFolders) { if (-not (Test-Path -LiteralPath (Join-Path $ArtRoot $folder))) { $haveArt = $false } }
if ($haveArt) { Skip 'The art pack is already there' }
else {
  $want = $Art -eq 'yes'
  if ($Art -eq 'ask') { $want = Ask-YesNo 'Download the sharper gear pictures and scenes (about 210 MB)?' }
  if ($want) {
    New-Item -ItemType Directory -Force -Path $ArtRoot | Out-Null
    $previous = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'
    try {
      foreach ($pack in $ArtPacks) {
        $zip = Join-Path $env:TEMP "$pack.zip"
        Say "  ..  Downloading $pack"
        Invoke-WebRequest -UseBasicParsing "$ArtRepo/releases/download/$ArtTag/$pack.zip" -OutFile $zip -ErrorAction Stop
        Expand-Archive -LiteralPath $zip -DestinationPath $ArtRoot -Force -ErrorAction Stop
        Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
      }
    } catch {
      Stop-Setup "The art pack could not be downloaded ($($_.Exception.Message)). The editor works without it."
    } finally { $ProgressPreference = $previous }
    Done "Art pack ($ArtTag) in $ArtRoot"
  } else { Skip 'No art pack (run setup again to get it later)' }
}

# 8. The TONE3000 Publishable Key, saved once (T3K_PUBLISHABLE_KEY still wins when it is set)
function Test-PublishableKey([string]$value) { return $value -match '^t3k_pub_\S+$' }
if ($Key -eq 'skip') { Skip 'TONE3000 key left out' }
elseif ($Key) {
  if (-not (Test-PublishableKey $Key)) { Stop-Setup 'That is not a TONE3000 Publishable Key: it starts with t3k_pub_. Never use a Secret Key.' }
  New-Item -ItemType Directory -Force -Path $SettingsFolder | Out-Null
  [IO.File]::WriteAllText($KeyFile, $Key, (New-Object Text.UTF8Encoding $false))
  Done 'TONE3000 key saved'
} elseif (Test-Path -LiteralPath $KeyFile) { Skip 'A TONE3000 key is already saved' }
else {
  Say ''
  Say 'TONE3000 (optional): to browse and preview tones from TONE3000, paste your own Publishable Key.'
  Say 'It is on tone3000.com under Settings > API Keys and starts with t3k_pub_. Never paste a Secret Key.'
  while ($true) {
    $entered = (Read-Host 'Publishable Key (press Enter to skip)').Trim()
    if (-not $entered) { Skip 'TONE3000 key left out (run setup again to add it)'; break }
    if (Test-PublishableKey $entered) {
      New-Item -ItemType Directory -Force -Path $SettingsFolder | Out-Null
      [IO.File]::WriteAllText($KeyFile, $entered, (New-Object Text.UTF8Encoding $false))
      Done 'TONE3000 key saved'
      break
    }
    Say 'That is not a Publishable Key (it starts with t3k_pub_). Try again, or press Enter to skip.'
  }
}

Say ''
Say 'Setup is done. Start HX Edit Unbound with:  .\start.ps1'
