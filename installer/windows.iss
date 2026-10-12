; Built by installer/build_installer.py, which passes AppVersion,
; SourceDir (the PyInstaller app folder), OutputDir and IconFile

#define AppName "Image Studio"
#define AppExe "Image Studio.exe"

[Setup]
AppId={{9E3B6C2A-6F0B-4E7B-9C77-1C2B5E8A4D11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=The Design Mall
DefaultDirName={localappdata}\Programs\{#AppName}
DisableProgramGroupPage=yes
DisableDirPage=yes
; Per-user install: no administrator password
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename={#AppName} Setup {#AppVersion}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

; An upgrade replaces the whole bundle, so no old files are left in it
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; The window's WebView2 data, created when the app runs
[UninstallDelete]
Type: filesandordirs; Name: "{app}\{#AppExe}.WebView2"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
