; Inno Setup recipe for OmniShell-Setup.exe. Installs for the current user, so it never
; asks for administrator rights.
; iscc /DVersion=4.0.0 packaging\windows.iss

#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{6E5B7C0A-6C1F-4C52-9E0B-2B6E1B0C9A47}
AppName=OmniShell
AppVersion={#Version}
AppPublisher=Sarfaraz
AppPublisherURL=https://github.com/sfaz01/OmniShell-V3.1
DefaultDirName={autopf}\OmniShell
DefaultGroupName=OmniShell
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesEnvironment=yes
LicenseFile=..\LICENSE
SetupIconFile=omnishell.ico
UninstallDisplayIcon={app}\omni.exe
OutputDir=..\dist
OutputBaseFilename=OmniShell-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: path; Description: "Let me type ""omni"" in any terminal"
Name: desktop; Description: "Add the dashboard to the desktop"; Flags: unchecked

[InstallDelete]
; Files of an older version must not mix with the new one.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\omni\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\OmniShell"; Filename: "{app}\omni.exe"; WorkingDir: "{%USERPROFILE}"
Name: "{group}\OmniShell Dashboard"; Filename: "{app}\omni.exe"; Parameters: "web"; WorkingDir: "{%USERPROFILE}"
Name: "{userdesktop}\OmniShell Dashboard"; Filename: "{app}\omni.exe"; Parameters: "web"; WorkingDir: "{%USERPROFILE}"; Tasks: desktop

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}"; Tasks: path; Check: NotOnPath

[Run]
Filename: "{app}\omni.exe"; Parameters: "web"; WorkingDir: "{%USERPROFILE}"; Description: "Open the dashboard"; Flags: postinstall nowait skipifsilent

[Code]
function UserPath: String;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Result) then
    Result := '';
end;

function NotOnPath: Boolean;
begin
  Result := Pos(';' + Uppercase(ExpandConstant('{app}')) + ';', ';' + Uppercase(UserPath) + ';') = 0;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Path, Entry: String;
  Position: Integer;
begin
  if Step <> usPostUninstall then
    exit;
  { Take our folder out of PATH and leave everything else as it is. }
  Path := UserPath;
  Entry := ';' + ExpandConstant('{app}');
  Position := Pos(Uppercase(Entry) + ';', Uppercase(Path) + ';');
  if Position > 0 then
  begin
    Delete(Path, Position, Length(Entry));
    RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Path);
  end;
end;
