; GEMO Bridge installer script for Inno Setup 6.3 or newer.
;
; SECURITY: The installer produced by this script is unsigned. Do not publicly
; distribute it until both the executable and the installer have been signed
; with a trusted code-signing certificate and a trusted timestamp. Never commit
; certificates, passwords, or private keys to this repository.
;
; Build prerequisites:
;   1. Build dist\gemo-bridge\gemo-bridge.exe with PyInstaller.
;   2. Compile this script with ISCC.exe.
;
; The AppId is a stable placeholder for GEMO Bridge. Replace it once, before
; the first public release, and never change it afterwards: Windows uses it to
; identify upgrades and uninstall entries.

#define MyAppName "GEMO Bridge"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "GEMO"
#define MyAppExeName "gemo-bridge.exe"
#define MyAppId "{{6F44AA6B-5C57-4A0A-A312-3EA43F12B36D}"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion=0.1.0.0
VersionInfoProductVersion={#MyAppVersion}
DefaultDirName={autopf}\GEMO Bridge
DefaultGroupName=GEMO Bridge
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
OutputDir=Output
OutputBaseFilename=GEMO-Bridge-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
CloseApplications=yes
RestartApplications=no
ChangesEnvironment=yes
SetupLogging=yes

; Optional code-signing configuration. Enable only after the certificate is
; installed on the build machine or in the CI signing environment.
; SignTool=signtool sign /fd sha256 /tr http://timestamp.digicert.com /td sha256 /a $f

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "modifypath"; Description: "Add GEMO Bridge to the system PATH"; GroupDescription: "Additional tasks:"; Flags: unchecked

[Files]
Source: "..\dist\gemo-bridge\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\GEMO Bridge"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Comment: "Run the GEMO Bridge companion CLI"

[Registry]
Root: HKLM; Subkey: "SYSTEM\CurrentControlSet\Control\Session Manager\Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}"; Tasks: modifypath; Check: NeedsAddPath('{app}')

[Code]
const
  EnvironmentKey = 'SYSTEM\CurrentControlSet\Control\Session Manager\Environment';

function NeedsAddPath(Param: string): Boolean;
var
  ExistingPath: string;
  NewPath: string;
begin
  NewPath := ExpandConstant(Param);
  if not RegQueryStringValue(HKLM, EnvironmentKey, 'Path', ExistingPath) then
  begin
    Result := True;
    Exit;
  end;
  Result := Pos(';' + Lowercase(NewPath) + ';', ';' + Lowercase(ExistingPath) + ';') = 0;
end;

procedure RemoveFromPath(const Directory: string);
var
  Remaining: string;
  Rebuilt: string;
  Item: string;
  Separator: Integer;
begin
  if not RegQueryStringValue(HKLM, EnvironmentKey, 'Path', Remaining) then
    Exit;

  Rebuilt := '';
  while Remaining <> '' do
  begin
    Separator := Pos(';', Remaining);
    if Separator = 0 then
    begin
      Item := Remaining;
      Remaining := '';
    end
    else
    begin
      Item := Copy(Remaining, 1, Separator - 1);
      Delete(Remaining, 1, Separator);
    end;

    if (Item <> '') and (CompareText(Item, Directory) <> 0) then
    begin
      if Rebuilt <> '' then
        Rebuilt := Rebuilt + ';';
      Rebuilt := Rebuilt + Item;
    end;
  end;

  RegWriteExpandStringValue(HKLM, EnvironmentKey, 'Path', Rebuilt);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    RemoveFromPath(ExpandConstant('{app}'));
end;
