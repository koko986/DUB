#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#define AppRoot ".."
[Setup]
AppId={{1392302C-16A2-44D3-A26C-3A9D1CFDBC08}
AppName=Dub
AppVersion={#AppVersion}
AppPublisher=koko986
AppPublisherURL=https://github.com/koko986/DUB
AppSupportURL=https://github.com/koko986/DUB/issues
DefaultDirName={localappdata}\Programs\Dub
DefaultGroupName=Dub
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
WizardStyle=modern
SetupIconFile={#AppRoot}\assets\dub.ico
UninstallDisplayIcon={app}\Dub.exe
OutputDir={#AppRoot}\dist
OutputBaseFilename=Dub-Setup-{#AppVersion}-windows-x64
Compression=lzma2
SolidCompression=yes
DiskSpanning=no
ExtraDiskSpaceRequired=6442450944
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
InfoBeforeFile=installer-info.txt

[Files]
Source: "{#AppRoot}\Dub.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppRoot}\dub*.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppRoot}\dub.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppRoot}\setup.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppRoot}\install-desktop.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppRoot}\Install-Dub.cmd"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppRoot}\requirements*.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppRoot}\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppRoot}\burmese_dub\*.py"; DestDir: "{app}\burmese_dub"; Flags: ignoreversion recursesubdirs
Source: "{#AppRoot}\assets\*.ico"; DestDir: "{app}\assets"; Flags: ignoreversion
Source: "{#AppRoot}\assets\*.png"; DestDir: "{app}\assets"; Flags: ignoreversion
Source: "{#AppRoot}\assets\*.svg"; DestDir: "{app}\assets"; Flags: ignoreversion
Source: "windows-deps.ps1"; DestDir: "{app}\installer"; Flags: ignoreversion
Source: "bootstrap.ps1"; DestDir: "{app}\installer"; Flags: ignoreversion
Source: "THIRD-PARTY.md"; DestDir: "{app}\installer"; Flags: ignoreversion

[Icons]
Name: "{group}\Dub"; Filename: "{app}\Dub.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Dub"; Filename: "{app}\Dub.exe"; WorkingDir: "{app}"
Name: "{group}\Repair Dub setup"; Filename: "{app}\Install-Dub.cmd"; WorkingDir: "{app}"

[Run]
Filename: "{app}\Dub.exe"; Description: "Open Dub"; Flags: postinstall nowait skipifsilent; Check: DependenciesReady

[UninstallDelete]
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\.runtime"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\assets\fonts"
Type: filesandordirs; Name: "{app}\burmese_dub\__pycache__"
Type: filesandordirs; Name: "{app}\burmese_dub\desktop\__pycache__"

[Code]
var
  SetupComplete: Boolean;

function DependenciesReady: Boolean;
begin
  Result := SetupComplete;
end;

function GetCustomSetupExitCode: Integer;
begin
  if SetupComplete then Result := 0 else Result := 1;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ExitCode: Integer;
  Success: Boolean;
begin
  if CurStep = ssPostInstall then begin
    WizardForm.StatusLabel.Caption := 'Downloading and installing Python, video tools, voices and audio separation...';
    WizardForm.FilenameLabel.Caption := 'First setup needs internet and may take several minutes. Details: ' + ExpandConstant('{app}\.cache\install.log');
    repeat
      Success := Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
        '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\installer\bootstrap.ps1') + '"',
        ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ExitCode);
      if Success and (ExitCode = 0) and FileExists(ExpandConstant('{app}\.runtime\install-complete.txt')) then begin
        SetupComplete := True;
        Break;
      end;
      if WizardSilent then RaiseException('Dependency setup failed. See .cache\install.log and rerun setup.');
      if MsgBox('Dub could not finish downloading or installing its components.' + #13#10 +
        'Check your connection and retry. Completed downloads will be reused.' + #13#10 +
        ExpandConstant('Details: {app}\.cache\install.log'), mbError, MB_RETRYCANCEL) <> IDRETRY then
        RaiseException('Setup is incomplete. Run the installer again to resume.');
    until False;
  end;
end;
