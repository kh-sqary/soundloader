; ملف تثبيت ساوند لودر للويندوز (Inno Setup 6)
; iscc /DAppVer=2.1.N /DSrc=<staging> /DOut=<dist> SoundLoader.iss
#ifndef AppVer
  #define AppVer "2.1.0"
#endif
#define AppName "ساوند لودر"
#define Exe "{app}\python\SoundLoader.exe"

[Setup]
AppId={{6E2B9C8A-4F1D-4C5B-9E3A-5D1A0ADE2026}
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher=خالد شعبان
AppPublisherURL=https://kh-sqary.github.io/soundloader/
AppSupportURL=https://kh-sqary.github.io/soundloader/
DefaultDirName={localappdata}\Programs\SoundLoader
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#Out}
OutputBaseFilename=SoundLoader-windows-{#AppVer}-setup
SetupIconFile={#Src}\AppIcon.ico
UninstallDisplayIcon={app}\AppIcon.ico
UninstallDisplayName={#AppName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
#if FileExists(AddBackslash(CompilerPath) + "Languages\Arabic.isl")
Name: "ar"; MessagesFile: "compiler:Languages\Arabic.isl"
#endif
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
DeskIcon=أيقونة على سطح المكتب
RunApp=افتح ساوند لودر

[Tasks]
Name: "desktopicon"; Description: "{cm:DeskIcon}"

[InstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app"

[Files]
Source: "{#Src}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{#Exe}"; Parameters: """{app}\app\soundloader.py"""; WorkingDir: "{app}\app"; IconFilename: "{app}\AppIcon.ico"; AppUserModelID: "Khaled.SoundLoader"
Name: "{autodesktop}\{#AppName}"; Filename: "{#Exe}"; Parameters: """{app}\app\soundloader.py"""; WorkingDir: "{app}\app"; IconFilename: "{app}\AppIcon.ico"; AppUserModelID: "Khaled.SoundLoader"; Tasks: desktopicon

[Run]
Filename: "{#Exe}"; Parameters: """{app}\app\soundloader.py"""; WorkingDir: "{app}\app"; Description: "{cm:RunApp}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
