#define AppName "ClipDoodle"
#define AppVersion "0.1.0"
#define AppPublisher "ClipDoodle"
#define AppExeName "ClipDoodle.exe"

[Setup]
AppId={{7CBA5B3A-21E4-4D18-AB89-CLIPDOODLE0001}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\ClipDoodle
DefaultGroupName=ClipDoodle
OutputDir=..\dist
OutputBaseFilename=ClipDoodle-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#AppExeName}

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\ClipDoodle\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\ClipDoodle"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\ClipDoodle"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch ClipDoodle"; Flags: postinstall nowait skipifsilent
