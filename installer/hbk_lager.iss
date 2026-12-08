#define AppName "HBK Lager"
#define AppVersion "3.4.0"

[Setup]
AppId={{7B2E94D1-3C5A-4F68-A1D7-92E40B6C58F3}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={autopf}\HBK-Lager
DefaultGroupName=HBK Lager
OutputDir=..\dist-installer
OutputBaseFilename=HBK-Lager-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\hbk\assets\HBK.ico
UninstallDisplayIcon={app}\HBK-Lager.exe
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayName={#AppName}
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "Desktop-Verknüpfung erstellen"; GroupDescription: "Zusätzliche Symbole:"

[Files]
Source: "..\dist\HBK-Lager\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\HBK Lager"; Filename: "{app}\HBK-Lager.exe"
Name: "{autodesktop}\HBK Lager"; Filename: "{app}\HBK-Lager.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\HBK-Lager.exe"; Description: "HBK Lager jetzt starten"; Flags: nowait postinstall skipifsilent
