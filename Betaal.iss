; Installer for Betaal: current user only, no admin rights. Build: .\build-voice.ps1 -AssembleOnly -Installer
; An update never leaves a broken Betaal: the old program is moved aside (not deleted), the new one is copied, and the
; old one is deleted only after that worked. If anything fails, the old one is put back.
; ISCC /DTEST builds a test copy (tests\installer\run.ps1): its own name, folders and payload, so it never touches Betaal.
; ISCC /DEdition=small|medium builds that edition from dist\Betaal-<edition> (build-voice.ps1 -Edition stages it).
; Both share one AppId and data folder: installing one over another keeps notes, reminders and settings.
#ifndef Edition
  #define Edition "medium"
#endif
#if Edition == "small"
  #define EditionTitle "Small"
  #define MinFree "3000000000"
  #define FirstDownload "speech recognition the first time, about 0.5 GB"
#else
  #define EditionTitle "Medium"
  #define MinFree "9000000000"
  #define FirstDownload "its AI the first time, about 4 GB"
#endif
#ifndef Payload
  #define Payload "dist\Betaal-" + Edition
#endif
[Setup]
#ifdef TEST
AppId={{B6A3B1D2-5C1E-4E0B-9B7A-BE7AA10000FF}
AppName=Betaal Installer Test
DefaultDirName={%BETAAL_TEST_DIR}
UsePreviousAppDir=no
OutputBaseFilename=BetaalSetupTest
#else
AppId={{B6A3B1D2-5C1E-4E0B-9B7A-BE7AA1000001}
AppName=Betaal
DefaultDirName={localappdata}\Programs\Betaal
OutputBaseFilename=BetaalSetup-{#EditionTitle}
#endif
AppVersion=1.2.0
AppVerName=Betaal 1.2 {#EditionTitle}
AppPublisher=Ishaan
AppCopyright=© 2026 Ishaan
AppPublisherURL=https://github.com/RealPlayz16/betaal
VersionInfoVersion=1.2.0
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
OutputDir=dist
SetupIconFile=assets\betaal.ico
UninstallDisplayIcon={app}\Betaal.exe
WizardStyle=modern
; Zip unpacks several times faster than LZMA here, for a slightly bigger file.
Compression=zip/2
SolidCompression=no
CloseApplications=no
; Always keep a log (%TEMP%\Setup Log *.txt); errors name it.
SetupLogging=yes

[Tasks]
Name: desktop; Description: "Put Betaal on the desktop"
Name: startup; Description: "Start Betaal when I sign in"; Flags: unchecked

[Files]
Source: "assets\close-betaal.ps1"; Flags: dontcopy
Source: "assets\close-betaal.ps1"; DestDir: "{app}"; Flags: ignoreversion
#ifdef TEST
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; BeforeInstall: TestFailHere
#else
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif

#ifndef TEST
[Icons]
Name: "{userprograms}\Betaal"; Filename: "{app}\Betaal.exe"
Name: "{userdesktop}\Betaal"; Filename: "{app}\Betaal.exe"; Tasks: desktop
Name: "{userstartup}\Betaal"; Filename: "{app}\Betaal.exe"; Tasks: startup
#endif

#ifndef TEST
[Run]
Filename: "{app}\Betaal.exe"; Description: "Start Betaal (downloads {#FirstDownload})"; Flags: nowait postinstall skipifsilent
#endif

#if Edition == "small"
[InstallDelete]
; Moving from Medium to Small: Medium's voice files would otherwise stay behind (214 MB). Only Betaal's own folder.
Type: filesandordirs; Name: "{app}\models\pocket"
#endif

[UninstallDelete]
Type: files; Name: "{userstartup}\Betaal.lnk"

[Code]
// The program's own items. Everything else in the folder (the uninstaller, the close script) is left where it is.
const
  ItemCount = 4;
  WaitForFilesMs = 60000;

var
  Moved: array of String;
  Finished: Boolean;

function Item(I: Integer): String;
begin
  case I of
    0: Result := 'Betaal.exe';
    1: Result := '_internal';
    2: Result := 'ollama';
  else
    Result := 'VoiceWorker';
  end;
end;

function Previous: String;
begin
  Result := RemoveBackslashUnlessRoot(ExpandConstant('{app}')) + '.previous';
end;

function DataDir: String;
begin
#ifdef TEST
  Result := ExpandConstant('{%BETAAL_TEST_DATA}');
#else
  Result := ExpandConstant('{localappdata}\Betaal');
#endif
end;

function MinFreeBytes: Int64;
begin
  Result := {#MinFree};
#ifdef TEST
  if GetEnv('BETAAL_TEST_MIN_FREE') <> '' then Result := StrToInt64Def(GetEnv('BETAAL_TEST_MIN_FREE'), Result);
#endif
end;

#ifdef TEST
var FilesDone: Integer;
procedure TestFailHere;
begin
  FilesDone := FilesDone + 1;
  // A real copy error, as with a full disk or a locked file: a folder stands where the next file must go.
  if (GetEnv('BETAAL_TEST_FAIL_AT') <> '') and (FilesDone = StrToIntDef(GetEnv('BETAAL_TEST_FAIL_AT'), -1)) then begin
    Log('Test: blocking ' + ExpandConstant(CurrentFileName));
    ForceDirectories(ExpandConstant(CurrentFileName));
  end;
end;
#endif

// A rename is refused while anything has a file open inside, e.g. Windows Error Reporting after a crash.
// So keep trying for a while: those locks go away on their own.
function MoveWithRetry(Source, Dest: String): Boolean;
var Waited: Integer;
begin
  Waited := 0;
  Result := RenameFile(Source, Dest);
  while (not Result) and (Waited < WaitForFilesMs) do begin
    if Waited = 0 then Log('Still in use, waiting: ' + Source);
    Sleep(500);
    Waited := Waited + 500;
    Result := RenameFile(Source, Dest);
  end;
  if Result then Log('Moved ' + Source + ' to ' + Dest) else Log('Could not move ' + Source + ' (still in use)');
end;

// Puts the old program back: removes whatever the new one left in its place, then moves the old items back.
function PutBack: Boolean;
var I: Integer; App, Name: String;
begin
  Result := True;
  App := AddBackslash(ExpandConstant('{app}'));
  for I := 0 to ItemCount - 1 do begin
    Name := Item(I);
    if FileExists(AddBackslash(Previous) + Name) or DirExists(AddBackslash(Previous) + Name) then begin
      if DirExists(App + Name) then DelTree(App + Name, True, True, True)
      else if FileExists(App + Name) then DeleteFile(App + Name);
      if not MoveWithRetry(AddBackslash(Previous) + Name, App + Name) then Result := False;
    end;
  end;
  if Result then RemoveDir(Previous);
  Log('Put the previous Betaal back: ' + IntToStr(Ord(Result)));
end;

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
  if GetSpaceOnDisk64(ExpandConstant('{localappdata}'), Free, Total) and (Free < MinFreeBytes) then begin
    Log('Not enough free space: ' + IntToStr(Free div 1000000) + ' MB');
    SuppressibleMsgBox('Betaal needs about ' + IntToStr(MinFreeBytes div 1000000000) + ' GB of free space while it sets up. Please free some space and run this again.' + #13#10#13#10 + 'Nothing was changed.', mbError, MB_OK, IDOK);
    Result := False;
    Exit;
  end;
#if !defined(TEST) && Edition != "small"
  if not FileExists(ExpandConstant('{sys}\nvcuda.dll')) then
    Result := SuppressibleMsgBox('No NVIDIA graphics card was found.' + #13#10#13#10 +
      'Betaal {#EditionTitle} is made for PCs with an NVIDIA card with 8 GB of memory. On this PC its AI will be slow: questions can take 10 seconds or more.' + #13#10#13#10 +
      'Betaal Small is made for PCs like this one: instant commands, no AI download.' + #13#10#13#10 +
      'Install Betaal {#EditionTitle} anyway?', mbConfirmation, MB_YESNO, IDNO) = IDYES;
#endif
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var I: Integer; App, Name: String;
begin
  Result := '';
  App := AddBackslash(ExpandConstant('{app}'));
  if DirExists(Previous) then begin
    // An earlier update was cut off (e.g. the PC lost power). Whole old program back first, or tidy up.
    if FileExists(App + 'Betaal.exe') and not FileExists(AddBackslash(Previous) + 'Betaal.exe') then DelTree(Previous, True, True, True)
    else if not PutBack then begin
      Result := 'An earlier update of Betaal did not finish, and its files are still in use. Restart the PC and run this again.' + #13#10 + 'Details: ' + ExpandConstant('{log}');
      Exit;
    end;
  end;
  if not FileExists(App + 'Betaal.exe') then Exit;  // a first install
  ExtractTemporaryFile('close-betaal.ps1');
  if not CloseBetaal(ExpandConstant('{tmp}\close-betaal.ps1')) then begin
    Result := 'Betaal is still running. Quit it from its icon near the clock, then run this again. Nothing was changed.';
    Exit;
  end;
  if not ForceDirectories(Previous) then begin
    Result := 'Could not make the folder ' + Previous + '. Nothing was changed.' + #13#10 + 'Details: ' + ExpandConstant('{log}');
    Exit;
  end;
  for I := 0 to ItemCount - 1 do begin
    Name := Item(I);
    if FileExists(App + Name) or DirExists(App + Name) then begin
      if not MoveWithRetry(App + Name, AddBackslash(Previous) + Name) then begin
        PutBack;
        SetArrayLength(Moved, 0);  // already put back: no second message
        Result := 'Some of Betaal''s files are still in use, so it was not updated. Nothing was changed.' + #13#10 +
          'Wait a minute, or restart the PC, then run this again.' + #13#10 + 'Details: ' + ExpandConstant('{log}');
        Exit;
      end;
      SetArrayLength(Moved, GetArrayLength(Moved) + 1);
      Moved[GetArrayLength(Moved) - 1] := Name;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then begin
    Finished := True;
    if DirExists(Previous) then DelTree(Previous, True, True, True);
    Log('Update finished; the previous version was removed');
  end;
end;

procedure DeinitializeSetup;
begin
  if (GetArrayLength(Moved) > 0) and not Finished then begin
    Log('The update did not finish. Putting the previous Betaal back.');
    if PutBack then
      SuppressibleMsgBox('The update did not finish, so your previous Betaal was put back. It works as before.' + #13#10#13#10 +
        'Details: ' + ExpandConstant('{log}'), mbError, MB_OK, IDOK)
    else
      SuppressibleMsgBox('The update did not finish, and the previous Betaal could not be put back completely. Restart the PC and run this installer again: it finishes the job.' + #13#10#13#10 +
        'Details: ' + ExpandConstant('{log}'), mbError, MB_OK, IDOK);
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var Data: String;
begin
  if Step = usUninstall then CloseBetaal(ExpandConstant('{app}\close-betaal.ps1'));
  if (Step = usPostUninstall) and DirExists(Previous) then DelTree(Previous, True, True, True);
  Data := DataDir;
  if (Step = usPostUninstall) and DirExists(Data) then
    if SuppressibleMsgBox('Also delete the downloaded AI and your Betaal settings?' + #13#10 + Data, mbConfirmation, MB_YESNO, IDNO) = IDYES then
      DelTree(Data, True, True, True);
end;
