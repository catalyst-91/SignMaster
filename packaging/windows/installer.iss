; SIGNMASTER Server installer (Inno Setup 6). Built by build.ps1 / the Windows CI workflow.
; Produces SIGNMASTER-Server-Setup.exe. Data lives in %ProgramData%\SIGNMASTER and survives upgrades.
#ifndef AppVersion
  #define AppVersion "1.2.0"
#endif
#define AppName "SIGNMASTER Server"
#define SvcExe "SignmasterService.exe"

[Setup]
AppId={{6F3D1E8A-3C0B-4E8B-9C2A-51A7D2E9B8C1}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=SIGNMASTER
DefaultDirName={autopf}\SIGNMASTER
DefaultGroupName=SIGNMASTER
DisableProgramGroupPage=yes
OutputBaseFilename=SIGNMASTER-Server-Setup
OutputDir=output
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
WizardStyle=modern
SetupLogging=yes
UninstallDisplayIcon={app}\SignmasterManager.exe
CloseApplications=yes
MinVersion=10.0.17763

[Files]
Source: "dist\signmaster\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "tools\WinSW-x64.exe"; DestDir: "{app}"; DestName: "{#SvcExe}"; Flags: ignoreversion
Source: "SignmasterService.xml"; DestDir: "{app}"; Flags: ignoreversion
Source: "tools\ffmpeg\ffmpeg.exe"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "tools\ffmpeg\ffprobe.exe"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "tools\poppler\*"; DestDir: "{app}\poppler"; Flags: recursesubdirs ignoreversion skipifsourcedoesntexist

[Dirs]
Name: "{commonappdata}\SIGNMASTER"; Permissions: system-full admins-full
Name: "{commonappdata}\SIGNMASTER\logs"

[Icons]
Name: "{group}\SIGNMASTER Server Manager"; Filename: "{app}\SignmasterManager.exe"
Name: "{group}\Open SIGNMASTER dashboard"; Filename: "http://localhost:{code:GetPort}/"
Name: "{group}\Uninstall SIGNMASTER Server"; Filename: "{uninstallexe}"
Name: "{autodesktop}\SIGNMASTER Server Manager"; Filename: "{app}\SignmasterManager.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut for the Server Manager"; Flags: unchecked

[Run]
Filename: "{app}\signmaster.exe"; Parameters: "migrate"; StatusMsg: "Preparing the database…"; Flags: runhidden waituntilterminated
Filename: "{app}\{#SvcExe}"; Parameters: "install"; StatusMsg: "Registering the Windows service…"; Flags: runhidden waituntilterminated; Check: not ServiceExists
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""SIGNMASTER Server"""; Flags: runhidden waituntilterminated
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""SIGNMASTER Server"" dir=in action=allow protocol=TCP localport={code:GetPort} profile=domain,private"; StatusMsg: "Opening the firewall…"; Flags: runhidden waituntilterminated
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""SIGNMASTER Discovery"""; Flags: runhidden waituntilterminated
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""SIGNMASTER Discovery"" dir=in action=allow protocol=UDP localport=8089 profile=domain,private"; Flags: runhidden waituntilterminated
Filename: "{app}\{#SvcExe}"; Parameters: "start"; StatusMsg: "Starting SIGNMASTER…"; Flags: runhidden waituntilterminated
Filename: "http://localhost:{code:GetPort}/"; Description: "Open the dashboard"; Flags: postinstall shellexec nowait skipifsilent

[UninstallRun]
Filename: "{app}\{#SvcExe}"; Parameters: "stop"; Flags: runhidden waituntilterminated; RunOnceId: "StopSvc"
Filename: "{app}\{#SvcExe}"; Parameters: "uninstall"; Flags: runhidden waituntilterminated; RunOnceId: "DelSvc"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""SIGNMASTER Server"""; Flags: runhidden waituntilterminated; RunOnceId: "DelFw1"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""SIGNMASTER Discovery"""; Flags: runhidden waituntilterminated; RunOnceId: "DelFw2"

[Code]
var
  ConfigPage: TInputQueryWizardPage;
  AdminPage: TInputQueryWizardPage;

function DataDir: String; begin Result := ExpandConstant('{commonappdata}\SIGNMASTER'); end;
function EnvFile: String; begin Result := DataDir + '\signmaster.env'; end;

function ServiceExists: Boolean;
var Code: Integer;
begin
  Result := Exec(ExpandConstant('{sys}\sc.exe'), 'query SIGNMASTER', '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

function ExistingPort: String;
var Lines: TArrayOfString; I: Integer;
begin
  Result := '8080';
  if LoadStringsFromFile(EnvFile, Lines) then
    for I := 0 to GetArrayLength(Lines) - 1 do
      if Pos('SIGNMASTER_PORT=', Lines[I]) = 1 then Result := Copy(Lines[I], 17, 10);
end;

function GetPort(Param: String): String;
begin
  if ConfigPage <> nil then Result := Trim(ConfigPage.Values[0]) else Result := ExistingPort;
  if Result = '' then Result := '8080';
end;

function IsUpgrade: Boolean; begin Result := FileExists(DataDir + '\signmaster.db'); end;

procedure InitializeWizard;
begin
  ConfigPage := CreateInputQueryPage(wpSelectDir, 'Network', 'Which port should SIGNMASTER use?',
    'Players and browsers connect to this port. Keep 8080 unless another program already uses it.');
  ConfigPage.Add('Port:', False);
  ConfigPage.Values[0] := ExistingPort;
  AdminPage := CreateInputQueryPage(ConfigPage.ID, 'Administrator', 'Create the first administrator',
    'You can leave this empty and create the administrator in the browser after installation.');
  AdminPage.Add('Username:', False);
  AdminPage.Add('Password (10+ characters, upper and lower case and a number):', True);
  AdminPage.Add('Confirm password:', True);
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = AdminPage.ID) and IsUpgrade;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var P: Integer;
begin
  Result := True;
  if CurPageID = ConfigPage.ID then begin
    P := StrToIntDef(Trim(ConfigPage.Values[0]), 0);
    if (P < 1) or (P > 65535) then begin MsgBox('Enter a port between 1 and 65535.', mbError, MB_OK); Result := False; end;
  end;
  if (CurPageID = AdminPage.ID) and (AdminPage.Values[0] <> '') then begin
    if Length(AdminPage.Values[1]) < 10 then begin MsgBox('The password needs at least 10 characters.', mbError, MB_OK); Result := False; end
    else if AdminPage.Values[1] <> AdminPage.Values[2] then begin MsgBox('The passwords do not match.', mbError, MB_OK); Result := False; end;
  end;
end;

procedure StopService;
var Code: Integer;
begin
  if ServiceExists then begin
    Exec(ExpandConstant('{sys}\sc.exe'), 'stop SIGNMASTER', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(4000);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopService;  { upgrades and repairs replace files while the service is stopped }
  Result := '';
end;

procedure WriteEnv;
var Lines: TArrayOfString; I, N: Integer; Found: Boolean;
begin
  ForceDirectories(DataDir);
  Found := False;
  if LoadStringsFromFile(EnvFile, Lines) then begin
    N := GetArrayLength(Lines);
    for I := 0 to N - 1 do
      if Pos('SIGNMASTER_PORT=', Lines[I]) = 1 then begin Lines[I] := 'SIGNMASTER_PORT=' + GetPort(''); Found := True; end;
  end else N := 0;
  if not Found then begin SetArrayLength(Lines, N + 1); Lines[N] := 'SIGNMASTER_PORT=' + GetPort(''); end;
  SaveStringsToFile(EnvFile, Lines, False);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var Code: Integer;
begin
  if CurStep = ssInstall then WriteEnv;
  if (CurStep = ssPostInstall) and (AdminPage.Values[0] <> '') then begin
    Exec(ExpandConstant('{app}\signmaster.exe'), 'create-admin "' + AdminPage.Values[0] + '" --password "' + AdminPage.Values[1] + '"',
      '', SW_HIDE, ewWaitUntilTerminated, Code);
    if Code <> 0 then MsgBox('The administrator could not be created (the password may be too weak or the user may exist). Create it in the browser instead.', mbInformation, MB_OK);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and DirExists(DataDir) then
    if (not UninstallSilent) and (MsgBox('Also delete all SIGNMASTER data (database, media and backups) in ' + DataDir + '?' + #13#10 +
        'Choose No to keep it for a later reinstall.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES) then
      DelTree(DataDir, True, True, True);
end;
