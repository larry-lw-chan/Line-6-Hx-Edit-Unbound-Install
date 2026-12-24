#define MyAppName "HX Edit Unbound"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "HX Edit Unbound"
#define MyAppExeName "HX-Edit-Unbound.exe"
#ifndef PythonBase
	#error Build with build-inno.ps1 to supply a portable Python runtime.
#endif
#ifndef PythonSitePackages
	#error Build with build-inno.ps1 to supply the Python dependencies.
#endif
#ifndef LauncherPath
	#error Build with build-inno.ps1 to supply the launcher.
#endif

[Setup]
AppId={{D8D3F4CC-8F35-4E9B-BF5D-7B6E8D9E7C11}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableDirPage=no
AllowNoIcons=no
PrivilegesRequired=lowest
OutputDir=.
OutputBaseFilename=HX-Edit-Unbound-Setup-Inno
Compression=lzma2
SolidCompression=yes
SetupIconFile=HX-Edit-Unbound.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
french.namtraining=Installer le moteur de conversion NAM (téléchargement Internet, plusieurs centaines de Mo)
english.namtraining=Install NAM conversion engine (Internet download, several hundred MB)

[Tasks]
Name: "desktopicon"; Description: "Créer un raccourci sur le Bureau"; GroupDescription: "Raccourcis supplémentaires:"; Flags: checkedonce
Name: "startmenuicon"; Description: "Créer un raccourci dans le menu Démarrer"; GroupDescription: "Raccourcis supplémentaires:"; Flags: checkedonce
Name: "namtraining"; Description: "{cm:namtraining}"; GroupDescription: "Modules optionnels:"; Flags: unchecked

[Files]
Source: "{#LauncherPath}"; DestDir: "{app}"; DestName: "{#MyAppExeName}"; Flags: ignoreversion
Source: "HX-Edit-Unbound.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "start.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "demo-workbench.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "setup.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "install-nam-training.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\backend\src\*"; DestDir: "{app}\src"; Flags: ignoreversion recursesubdirs createallsubdirs
; The Windows native pieces (the C# sources and NamLibrary.exe), beside src\ as the backend looks for them.
Source: "..\..\backend\platform\windows\*"; DestDir: "{app}\platform\windows"; Flags: ignoreversion recursesubdirs createallsubdirs
; Copy the base interpreter and libraries, never the developer .venv (whose pyvenv.cfg/python launcher
; embeds the build machine Python path). This runtime runs from {app}\runtime after relocation.
Source: "{#PythonBase}\python*.exe"; DestDir: "{app}\runtime"; Flags: ignoreversion
Source: "{#PythonBase}\*.dll"; DestDir: "{app}\runtime"; Flags: ignoreversion
Source: "{#PythonBase}\LICENSE.txt"; DestDir: "{app}\runtime"; Flags: ignoreversion
Source: "{#PythonBase}\DLLs\*"; DestDir: "{app}\runtime\DLLs"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#PythonBase}\Lib\*"; DestDir: "{app}\runtime\Lib"; Excludes: "site-packages\*,__pycache__\*,test\*"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#PythonSitePackages}\*"; DestDir: "{app}\runtime\Lib\site-packages"; Excludes: "__pycache__\*,*.pyc"; Flags: ignoreversion recursesubdirs createallsubdirs
; The companion checkouts (the converter and the Floor tools) go in lib\, beside src\ and platform\ as the backend looks for them.
Source: "..\..\lib\helix-lt-nam\*"; DestDir: "{app}\lib\helix-lt-nam"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\lib\hx-unbound-floor\*"; DestDir: "{app}\lib\hx-unbound-floor"; Excludes: "helix-floor\build\*"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startmenuicon

[Run]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\install-nam-training.ps1"" -BasePython ""{app}\runtime\python.exe"""; Description: "{cm:namtraining}"; Tasks: namtraining; Flags: postinstall
Filename: "{app}\{#MyAppExeName}"; Description: "Démarrer {#MyAppName}"; Flags: shellexec nowait postinstall skipifsilent
