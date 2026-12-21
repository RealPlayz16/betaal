; Installer for Betaal: current user only, no admin rights. Build: .\build-voice.ps1 -AssembleOnly -Installer
[Setup]
AppId={{B6A3B1D2-5C1E-4E0B-9B7A-BE7AA1000001}
AppName=Betaal
AppVersion=1.0.0
AppVerName=Betaal 1.0
AppPublisher=Ishaan
AppCopyright=© 2026 Ishaan
AppPublisherURL=https://github.com/RealPlayz16/betaal
VersionInfoVersion=1.0.0
DefaultDirName={localappdata}\Programs\Betaal
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
OutputDir=dist
OutputBaseFilename=BetaalSetup
SetupIconFile=assets\betaal.ico
UninstallDisplayIcon={app}\Betaal.exe
WizardStyle=modern
; Zip unpacks several times faster than LZMA here, for a slightly bigger file.
Compression=zip/2
SolidCompression=no
CloseApplications=no

[Tasks]
Name: desktop; Description: "Put Betaal on the desktop"
Name: startup; Description: "Start Betaal when I sign in"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\ollama"
Type: filesandordirs; Name: "{app}\VoiceWorker"

[Files]
Source: "assets\close-betaal.ps1"; Flags: dontcopy
Source: "assets\close-betaal.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Betaal\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Betaal"; Filename: "{app}\Betaal.exe"
Name: "{userdesktop}\Betaal"; Filename: "{app}\Betaal.exe"; Tasks: desktop
Name: "{userstartup}\Betaal"; Filename: "{app}\Betaal.exe"; Tasks: startup

[Run]
Filename: "{app}\Betaal.exe"; Description: "Start Betaal (downloads its AI the first time, about 4 GB)"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{userstartup}\Betaal.lnk"

[Code]
// False: something from Betaal's folder is still running, so no file may be touched.
function CloseBetaal(Script: String): Boolean;
var Code: Integer;
begin
  Result := Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -ExecutionPolicy Bypass -File "' + Script + '" -Folder "' + ExpandConstant('{app}') + '"',
    '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

function InitializeSetup: Boolean;
var Free, Total: Int64;
begin
  Result := True;
  if GetSpaceOnDisk64(ExpandConstant('{localappdata}'), Free, Total) and (Free < 9000000000) then begin
    SuppressibleMsgBox('Betaal needs about 9 GB of free space while it sets up. Please free some space and run this again.', mbError, MB_OK, IDOK);
    Result := False;
    Exit;
  end;
  if not FileExists(ExpandConstant('{sys}\nvcuda.dll')) then
    Result := SuppressibleMsgBox('No NVIDIA graphics card was found.' + #13#10#13#10 +
      'Betaal is made for PCs with an NVIDIA card with 8 GB of memory. On this PC it will be slow: expect to wait 5 seconds or more for each command.' + #13#10#13#10 +
      'Install it anyway?', mbConfirmation, MB_YESNO, IDYES) = IDYES;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not FileExists(ExpandConstant('{app}\Betaal.exe')) then Exit;
  ExtractTemporaryFile('close-betaal.ps1');
  if not CloseBetaal(ExpandConstant('{tmp}\close-betaal.ps1')) then
    Result := 'Betaal is still running. Quit it from its icon near the clock, then run this again. Nothing was changed.';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var Data: String;
begin
  if Step = usUninstall then CloseBetaal(ExpandConstant('{app}\close-betaal.ps1'));
  Data := ExpandConstant('{localappdata}\Betaal');
  if (Step = usPostUninstall) and DirExists(Data) then
    if SuppressibleMsgBox('Also delete the downloaded AI and your Betaal settings?' + #13#10 + Data, mbConfirmation, MB_YESNO, IDNO) = IDYES then
      DelTree(Data, True, True, True);
end;
