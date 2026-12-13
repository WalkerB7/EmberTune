; EmberTune installer (Inno Setup 6). Build it via build.ps1, which passes
; /DMyAppVersion=<x.y.z> and /DMyAppRepo=<owner/name> from embertune/version.py.

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
#ifndef MyAppRepo
  #define MyAppRepo "WalkerB7/EmberTune"
#endif

#define MyAppName "EmberTune"
#define MyAppPublisher "WalkeBeast"
#define MyAppExeName "EmberTune.exe"
#define MyAppURL "https://github.com/" + MyAppRepo

[Setup]
; Never change AppId - updates rely on it to replace the existing installation.
AppId={{8F3B6C2A-4B7E-4F1A-9C3D-EMBERTUNE001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
VersionInfoVersion={#MyAppVersion}
; Per-user install into %LOCALAPPDATA%\Programs - no admin/UAC prompt, so the
; in-app updater can run the installer silently.
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#MyAppName}
DisableDirPage=auto
DisableProgramGroupPage=yes
DefaultGroupName={#MyAppName}
; All relative paths below are relative to the project root.
SourceDir=..
OutputDir=build\installer
OutputBaseFilename=EmberTune-Setup-{#MyAppVersion}
SetupIconFile=gui\web\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=auto

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "czech"; MessagesFile: "compiler:Languages\Czech.isl"

[CustomMessages]
english.RemoveUserData=Also remove EmberTune settings and the downloaded ffmpeg?%n%nYour music files are not affected.
czech.RemoveUserData=Odstranit také nastavení EmberTune a stažený ffmpeg?%n%nTvoje hudební soubory zůstanou beze změny.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Drop the previous version's bundled libraries so stale files never mix with new ones.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "build\dist\EmberTune\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; Normal install: optional "Launch EmberTune" checkbox on the last page.
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent
; In-app update (silent, started with /autoupdate=1): relaunch the app automatically.
Filename: "{app}\{#MyAppExeName}"; Flags: nowait; Check: IsAutoUpdate

[Code]
function IsAutoUpdate: Boolean;
begin
  Result := ExpandConstant('{param:autoupdate|0}') = '1';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent then
    if MsgBox(CustomMessage('RemoveUserData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{userappdata}\{#MyAppName}'), True, True, True);
end;
