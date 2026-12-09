#ifndef BundleDir
  #error "Provide the absolute directory containing codex-rc-desktop.exe."
#endif
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId=CodexRC.Desktop
AppName=Codex RC
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Codex RC
DefaultGroupName=Codex RC
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
AppMutex=Local\CodexRC.Desktop
CloseApplications=no
RestartApplications=no
OutputBaseFilename=codex-rc-setup-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
#ifdef ChineseMessages
Name: "chinesesimplified"; MessagesFile: "{#ChineseMessages}"
#endif

[Files]
Source: "{#BundleDir}\codex-rc-desktop.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Codex RC"; Filename: "{app}\codex-rc-desktop.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\codex-rc-desktop.exe"; Description: "{cm:LaunchProgram,Codex RC}"; Flags: nowait postinstall skipifsilent
