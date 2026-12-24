[CmdletBinding()]
param(
  [string]$Version = '1.1.0',
  [string]$OutputZip = ''
)

$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $OutputZip) {
  $OutputZip = Join-Path $Here 'dist\HX-Edit-Unbound-Setup-macOS.zip'
}

$Python = ''
$localVenvPy = Join-Path $Here '.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $localVenvPy) {
  $Python = $localVenvPy
} else {
  $cmdPy = Get-Command python -ErrorAction SilentlyContinue
  if ($cmdPy) { $Python = $cmdPy.Source }
  else {
    $cmdLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($cmdLauncher) { $Python = (& $cmdLauncher.Source -3 -c "import sys; print(sys.executable)") }
  }
}
if (-not $Python) { throw 'Python 3 was not found to package the macOS installer archive.' }

$Script = @'
import os
import stat
import sys
import zipfile
from pathlib import Path

root = Path(sys.argv[1]).resolve()
out_zip = Path(sys.argv[2]).resolve()
version = sys.argv[3]
prefix = Path("HX-Edit-Unbound-Setup-macOS")

LF_EXTENSIONS = {".sh", ".command", ".py", ".pyw", ".js", ".html", ".css", ".md", ".txt", ".csv", ".yml", ".yaml", ".json", ".m"}
EXEC_EXTENSIONS = {".sh", ".command"}
SKIP_DIR_NAMES = {".git", ".venv", "__pycache__", "build", "dist"}
SKIP_FILE_SUFFIXES = {".exe", ".dll", ".pdb", ".msi"}

out_zip.parent.mkdir(parents=True, exist_ok=True)


def add_file(zf: zipfile.ZipFile, src: Path, arc_rel: Path, force_exec: bool = False):
    data = src.read_bytes()
    suffix = src.suffix.lower()
    if suffix in LF_EXTENSIONS:
        data = data.replace(b"\r\n", b"\n")
    is_exec = force_exec or (suffix in EXEC_EXTENSIONS)
    info = zipfile.ZipInfo((prefix / arc_rel).as_posix())
    info.create_system = 3  # Unix permissions preserved by macOS Archive Utility / unzip
    info.external_attr = (stat.S_IFREG | (0o755 if is_exec else 0o644)) << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    zf.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)


def add_tree(zf: zipfile.ZipFile, src_dir: Path, dst_rel: Path, extra_skip_rel: set[str] | None = None):
    if not src_dir.is_dir():
        return
    extra_skip_rel = extra_skip_rel or set()
    for dirpath, dirnames, filenames in os.walk(src_dir):
        current = Path(dirpath)
        rel_dir = current.relative_to(src_dir)
        dirnames[:] = [
            d for d in sorted(dirnames)
            if d not in SKIP_DIR_NAMES
            and (rel_dir / d).as_posix() not in extra_skip_rel
        ]
        for fname in sorted(filenames):
            fpath = current / fname
            if fpath.suffix.lower() in SKIP_FILE_SUFFIXES:
                continue
            add_file(zf, fpath, dst_rel / rel_dir / fname)


# A repository checkout keeps the app in backend/ (src/ and platform/) and the converter and Floor tools in lib/;
# an unpacked installer keeps everything beside its macos/ scripts.
repo_root = root.parent.parent if (root.parent.parent / "backend" / "src").is_dir() else root.parent
app_root = repo_root / "backend" if (repo_root / "backend" / "src").is_dir() else repo_root

with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    add_file(zf, root / "Installer HX Edit Unbound.command", Path("Installer HX Edit Unbound.command"), force_exec=True)
    add_file(zf, root / "Desinstaller HX Edit Unbound.command", Path("Desinstaller HX Edit Unbound.command"), force_exec=True)

    for item in ("README-MACOS.md", "HX-Edit-Unbound.png", "HX-Edit-Unbound.ico"):
        p = root / item
        if p.is_file():
            add_file(zf, p, Path(item))
    for item in ("helix_native.py",):
        p = app_root / "src" / item
        if p.is_file():
            add_file(zf, p, Path(item))
    for item in ("requirements-dev.txt", "requirements-train.txt"):
        p = app_root / item
        if p.is_file():
            add_file(zf, p, Path(item))

    for doc in ("HX-Edit-Unbound-Manual-macOS-EN.pdf", "HX-Edit-Unbound-Manual-macOS-FR.pdf", "HX-Edit-Unbound-Manual-EN.pdf", "HX-Edit-Unbound-Manual-FR.pdf", "FLOOR-SETUP.md"):
        p = root / "docs" / doc
        if not p.is_file():
            p = root / "docs" / "guide" / doc
        if p.is_file():
            add_file(zf, p, Path("docs") / doc)
    add_tree(zf, root / "docs" / "guide", Path("docs") / "guide")

    add_tree(zf, root, Path("macos"), extra_skip_rel={"docs", "dist"})
    add_tree(zf, app_root / "src", Path("src"))
    add_tree(zf, app_root / "platform" / "macos", Path("platform/macos"))

    lt_dir = repo_root / "lib" / "helix-lt-nam"
    fl_dir = repo_root / "lib" / "hx-unbound-floor"
    add_tree(zf, lt_dir, Path("lib/helix-lt-nam"))
    add_tree(zf, fl_dir, Path("lib/hx-unbound-floor"), extra_skip_rel={"helix-floor/build"})

print(f"Built standalone macOS installer ZIP ({version}): {out_zip} ({out_zip.stat().st_size} bytes)")
'@

$tempPy = Join-Path $env:TEMP ('build_standalone_mac_zip_' + [Guid]::NewGuid().ToString('N') + '.py')
try {
  [IO.File]::WriteAllText($tempPy, $Script, (New-Object Text.UTF8Encoding $false))
  & $Python $tempPy $Here $OutputZip $Version
  if ($LASTEXITCODE -ne 0) { throw 'macOS ZIP packager failed.' }
} finally {
  Remove-Item -LiteralPath $tempPy -Force -ErrorAction SilentlyContinue
}
