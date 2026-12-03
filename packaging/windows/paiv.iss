; Build the per-user paiv installer with Inno Setup 6.
; Build first with packaging/build-windows.ps1, then compile:
;   ISCC.exe /DMyAppVersion=0.1.4 packaging\windows\paiv.iss

#define MyAppName "paiv"
#ifndef MyAppVersion
  #define MyAppVersion "0.1.4"
#endif
#define MyAppPublisher "ttsimonerd"
#define MyAppURL "https://github.com/ttsimonerd/paiv"

[Setup]
AppId={{7C3B0E1A-9F2D-4B6A-8E4C-1D5A2F6B9C70}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\paiv
DefaultGroupName=paiv
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\..\dist
OutputBaseFilename=paiv-{#MyAppVersion}-windows-x64-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
UninstallDisplayName=paiv
UninstallDisplayIcon={app}\paivw.exe
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=paiv installer
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"

[Files]
Source: "..\..\dist\paiv\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\paiv"; Filename: "{app}\paivw.exe"
Name: "{autoprograms}\paiv setup"; Filename: "{app}\paiv.exe"; Parameters: "setup"
Name: "{autoprograms}\paiv doctor"; Filename: "{app}\paiv.exe"; Parameters: "doctor"
Name: "{autodesktop}\paiv"; Filename: "{app}\paivw.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\paiv.exe"; Parameters: "setup --pause"; Description: "Configure paiv (model and shortcut)"; Flags: postinstall nowait skipifsilent runasoriginaluser

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
