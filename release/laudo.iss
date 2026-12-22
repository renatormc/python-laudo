; Windows installer (Inno Setup 6), compiled by release/build.py:
;   iscc /DAppVersion=x.y.z release\laudo.iss
; Installs for the current user only: no administrator password.

#ifndef AppVersion
  #error Informe /DAppVersion=x.y.z
#endif

[Setup]
; Never change: it is how a new version finds the installed one.
AppId={{6B0C7E5E-3C0B-4B0E-9C55-6D1C0E5A7F21}
AppName=Laudo
AppVersion={#AppVersion}
AppPublisher=renatormc
AppPublisherURL=https://github.com/renatormc/python-laudo
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\Laudo
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes
CloseApplications=yes
RestartApplications=no
SetupIconFile=..\build\laudo.ico
UninstallDisplayIcon={app}\laudo.exe
OutputDir=..\dist
OutputBaseFilename=laudo-windows-x86_64-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Libraries of the previous version.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\laudo\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; Same shortcut name and registry keys that versions up to 0.6.1 created from the window.
Name: "{autoprograms}\Laudo"; Filename: "{app}\laudo.exe"; Comment: "Editor de laudos"
Name: "{autodesktop}\Laudo"; Filename: "{app}\laudo.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.lau"; ValueType: string; ValueData: "laudo.lau"; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\laudo.lau"; ValueType: string; ValueData: "Laudo"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\laudo.lau\DefaultIcon"; ValueType: string; ValueData: "{app}\laudo.exe,0"
Root: HKA; Subkey: "Software\Classes\laudo.lau\shell\open\command"; ValueType: string; ValueData: """{app}\laudo.exe"" ""%1"""

[Run]
Filename: "{app}\laudo.exe"; Description: "{cm:LaunchProgram,Laudo}"; Flags: nowait postinstall skipifsilent
