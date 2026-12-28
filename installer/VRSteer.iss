; VR-Steer one-click installer
;
; Bundles the already-built WheelBridge.exe and the vJoy driver installer into a
; single VRSteer-Setup.exe. Nothing here changes receiver.py, build_exe.py or the
; tray behaviour -- this is packaging only.
;
; Compile with:  python installer\build_installer.py
;           or:  ISCC.exe installer\VRSteer.iss
;
; Requires Inno Setup 6 to COMPILE. Nothing is required to RUN the result.

#define AppName        "VR-Steer"
#define AppVersion     "1.0.0"
#define AppPublisher   "VR-Steer"
#define ExeName        "WheelBridge.exe"
#define VJoySetup      "vJoySetup.exe"

[Setup]
; Keep this GUID stable across releases -- it is how Windows recognises an
; upgrade rather than a second parallel install.
AppId={{5055812F-8EE0-4954-8F0C-7F19E463E5B5}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
VersionInfoVersion={#AppVersion}

; Per-user install: no admin needed for our own files, and the Startup shortcut
; lands in the profile that actually runs it. vJoy's own installer elevates
; itself only if it has to run.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\VR-Steer
DisableDirPage=yes
DisableProgramGroupPage=yes
DefaultGroupName={#AppName}

OutputDir=.
OutputBaseFilename=VRSteer-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#AppName} (WheelBridge receiver)
UninstallDisplayIcon={app}\{#ExeName}
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\pc\dist\{#ExeName}"; DestDir: "{app}"; Flags: ignoreversion
; Always packed inside the setup exe; only extracted when vJoy is absent.
Source: "..\{#VJoySetup}"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: VJoyMissing

[Icons]
; This is the auto-start -- same effect as the old install_autostart.py.
Name: "{userstartup}\WheelBridge"; Filename: "{app}\{#ExeName}"; WorkingDir: "{app}"; Comment: "WheelBridge - phone steering wheel receiver"
Name: "{group}\WheelBridge"; Filename: "{app}\{#ExeName}"; WorkingDir: "{app}"

[Run]
; Runs during install, before the finish page, and only when vJoy is missing.
; vJoy is a signed kernel driver, so its own UI appears and UAC prompts -- that
; cannot be made silent, but it happens as part of this flow.
Filename: "{tmp}\{#VJoySetup}"; \
    StatusMsg: "Installing the vJoy driver (its own installer will appear)..."; \
    Flags: shellexec waituntilterminated; \
    Check: VJoyMissing

; Standard "launch it now" checkbox on the finish page.
Filename: "{app}\{#ExeName}"; \
    Description: "Launch WheelBridge now"; \
    Flags: nowait postinstall skipifsilent

[UninstallDelete]
; The tray app writes its log into the same folder; remove it so nothing is
; left orphaned behind the uninstaller.
Type: files;      Name: "{app}\wheelbridge.log"
Type: files;      Name: "{app}\wheelbridge.log.1"
Type: files;      Name: "{app}\web-cert*.pem"
Type: files;      Name: "{app}\wheelbridge.pid"
Type: files;      Name: "{app}\connect-page.txt"
Type: dirifempty; Name: "{app}"

[Code]

{ ---------- vJoy detection ----------------------------------------------- }

function VJoyInstalled: Boolean;
begin
  { The driver service key is written by every vJoy version and lives in the
    SYSTEM hive, which is not WOW64-redirected, so this is readable from a
    32-bit unelevated setup process. The file checks cover an unusual path. }
  Result :=
    RegKeyExists(HKEY_LOCAL_MACHINE, 'SYSTEM\CurrentControlSet\Services\vjoy') or
    FileExists(ExpandConstant('{sd}\Program Files\vJoy\x64\vJoyInterface.dll')) or
    FileExists(ExpandConstant('{sd}\Program Files\vJoy\x86\vJoyInterface.dll')) or
    FileExists(ExpandConstant('{sd}\Program Files (x86)\vJoy\x86\vJoyInterface.dll'));
end;

function VJoyMissing: Boolean;
begin
  Result := not VJoyInstalled;
end;

{ ---------- stop a running copy before replacing the exe ------------------ }

procedure StopWheelBridge;
var
  ResultCode: Integer;
begin
  { Inno cannot overwrite a running exe, and the uninstaller cannot delete one.
    The tray app has no command-line interface, so taskkill is the way. }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#ExeName}', '',
       SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopWheelBridge;
  Result := '';
end;

{ ---------- optional vJoy removal during uninstall ------------------------ }

function GetVJoyUninstallString(var Command: String): Boolean;
var
  Roots: array[0..1] of String;
  Names: TArrayOfString;
  I, R: Integer;
  Base, Key, DisplayName, UninstallString: String;
begin
  Result := False;
  Roots[0] := 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall';
  Roots[1] := 'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall';

  for R := 0 to 1 do
  begin
    Base := Roots[R];
    if RegGetSubkeyNames(HKEY_LOCAL_MACHINE, Base, Names) then
    begin
      for I := 0 to GetArrayLength(Names) - 1 do
      begin
        Key := Base + '\' + Names[I];
        if RegQueryStringValue(HKEY_LOCAL_MACHINE, Key, 'DisplayName', DisplayName) then
        begin
          if Pos('vjoy', Lowercase(DisplayName)) > 0 then
          begin
            if RegQueryStringValue(HKEY_LOCAL_MACHINE, Key, 'UninstallString', UninstallString) then
            begin
              Command := UninstallString;
              Result := True;
              Exit;
            end;
          end;
        end;
      end;
    end;
  end;
end;

procedure MaybeUninstallVJoy;
var
  Command, Params: String;
  P, ResultCode: Integer;
begin
  if not VJoyInstalled then
    Exit;

  if MsgBox('Also uninstall the vJoy driver?' + #13#10 + #13#10 +
            'Choose No if anything else on this PC uses vJoy -- other games and ' +
            'controller tools share it. VR-Steer itself is already removed either way.',
            mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
    Exit;

  if not GetVJoyUninstallString(Command) then
  begin
    MsgBox('Could not find the vJoy uninstaller. Remove "vJoy Device Driver" from ' +
           'Settings > Apps if you still want it gone.', mbInformation, MB_OK);
    Exit;
  end;

  { UninstallString is normally a quoted path with no arguments. Split off any
    arguments and strip the quotes so ShellExec gets a bare filename. }
  Params := '';
  if Copy(Command, 1, 1) = '"' then
  begin
    Delete(Command, 1, 1);
    P := Pos('"', Command);
    if P > 0 then
    begin
      Params := Trim(Copy(Command, P + 1, Length(Command)));
      Command := Copy(Command, 1, P - 1);
    end;
  end;

  { The driver uninstall needs admin; our per-user uninstaller is not elevated,
    so ask for elevation explicitly. }
  if not ShellExec('runas', Command, Params, '', SW_SHOW, ewWaitUntilTerminated, ResultCode) then
    MsgBox('The vJoy uninstaller could not be started.', mbInformation, MB_OK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopWheelBridge;

  if CurUninstallStep = usPostUninstall then
    MaybeUninstallVJoy;
end;
