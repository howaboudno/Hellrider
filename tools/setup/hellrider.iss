; Hellrider-Setup.exe (Inno Setup 6). tools/setup/build.py runs this over dist\stage.
; Installs for this Windows user, without administrator rights, as normal files.
; /DTest makes the test edition: its own folder, shortcut and settings, beside the daily one.
; Without questions: Hellrider-Setup.exe /VERYSILENT [/FROM="C:\old\Hellrider"] [/NOSTART]

#ifdef Test
  #define Name "Hellrider Test"
  #define Id "{{6E1D6E0C-7E0B-4B53-9C0B-6B1E5D0F7A02}"
  #define Out "Hellrider-Test-Setup"
#else
  #define Name "Hellrider"
  #define Id "{{6E1D6E0C-7E0B-4B53-9C0B-6B1E5D0F7A01}"
  #define Out "Hellrider-Setup"
#endif

[Setup]
AppId={#Id}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version} (build {#Build})
AppPublisher=Hellrider
AppPublisherURL=https://github.com/howaboudno/Hellrider
DefaultDirName={localappdata}\Programs\{#Name}
DisableDirPage=auto
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist
OutputBaseFilename={#Out}
SetupIconFile=..\..\dist\stage\versions\{#Program}\static\icon.ico
UninstallDisplayIcon={app}\Hellrider.exe
UninstallDisplayName={#Name}
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Files]
Source: "..\..\dist\stage\Hellrider.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\dist\stage\current.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\dist\stage\versions\{#Program}\*"; DestDir: "{app}\versions\{#Program}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\dist\stage\runtime\{#Runtime}\*"; DestDir: "{app}\runtime\{#Runtime}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "find_old.ps1"; Flags: dontcopy
Source: "..\stop.ps1"; Flags: dontcopy

[Icons]
Name: "{autodesktop}\{#Name}"; Filename: "{app}\Hellrider.exe"
Name: "{autoprograms}\{#Name}"; Filename: "{app}\Hellrider.exe"
Name: "{autoprograms}\{#Name} Preview"; Filename: "{app}\Hellrider.exe"; Parameters: "--preview"

[Run]
Filename: "{app}\Hellrider.exe"; Description: "Start {#Name} now"; Flags: postinstall nowait skipifsilent
Filename: "{app}\Hellrider.exe"; Parameters: "--quiet"; Flags: nowait; Check: SilentStart

[UninstallRun]
Filename: "{app}\runtime\{#Runtime}\python.exe"; Parameters: "-m app.uninstall"; WorkingDir: "{app}\versions\{#Program}"; Flags: runhidden skipifdoesntexist; RunOnceId: "app"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\versions"
Type: filesandordirs; Name: "{app}\runtime"

[Code]
var
  OldPage: TInputQueryWizardPage;

function SilentStart: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:NOSTART|no}') = 'no') and (Pos('/NOSTART', Uppercase(GetCmdTail)) = 0);
end;

function PowerShell(Script, Args: String): Integer;
begin
  ExtractTemporaryFile(Script);
  if not Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{tmp}\') + Script + '" ' + Args,
              '', SW_HIDE, ewWaitUntilTerminated, Result) then
    Result := -1;
end;

function FindOld: String;
var
  Found: AnsiString;
  F: String;
begin
  Result := ExpandConstant('{param:FROM|}');
  if (Result = '') and not WizardSilent then begin
    F := ExpandConstant('{tmp}\old.txt');
    PowerShell('find_old.ps1', '-Out "' + F + '" -Not "' + ExpandConstant('{localappdata}\Programs\{#Name}') + '"');
    if LoadStringFromFile(F, Found) then
      Result := UTF8Decode(Found);
  end;
end;

procedure BrowseOld(Sender: TObject);
var
  Folder: String;
begin
  Folder := OldPage.Values[0];
  if BrowseForFolder('The Hellrider to copy from:', Folder, False) then
    OldPage.Values[0] := Folder;
end;

// not a CreateInputDirPage: that one refuses an empty box, so nobody could start fresh
procedure InitializeWizard;
var
  Browse: TNewButton;
begin
  OldPage := CreateInputQueryPage(wpSelectDir, 'Your voices, sounds and settings',
    'Copy them from the Hellrider you use now?',
    'Setup copies them from this folder and changes nothing in it. Leave the box empty to start fresh.');
  OldPage.Add('The Hellrider to copy from:', False);
  Browse := TNewButton.Create(OldPage);
  Browse.Parent := OldPage.Surface;
  Browse.Caption := SetupMessage(msgButtonWizardBrowse);
  Browse.Width := ScaleX(90);
  Browse.Height := ScaleY(25);
  Browse.Left := OldPage.SurfaceWidth - Browse.Width;
  Browse.Top := OldPage.Edits[0].Top + OldPage.Edits[0].Height + ScaleY(8);
  Browse.OnClick := @BrowseOld;
  OldPage.Values[0] := FindOld;
end;

function HasOwnSettings: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\data\settings.json'));
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = OldPage.ID) and HasOwnSettings;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = OldPage.ID) and (OldPage.Values[0] <> '') and not DirExists(AddBackslash(OldPage.Values[0]) + 'data') then begin
    MsgBox('There is no Hellrider in that folder. Choose the folder that has "data" in it, or leave the box empty.', mbError, MB_OK);
    Result := False;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  // the copy being replaced must not run; another Hellrider keeps playing until this one starts
  if DirExists(ExpandConstant('{app}\versions')) then
    PowerShell('stop.ps1', '-Window -Port 1 -Root "' + ExpandConstant('{app}') + '"');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if CurStep <> ssPostInstall then exit;
  if (OldPage.Values[0] <> '') and not HasOwnSettings then begin
    WizardForm.StatusLabel.Caption := 'Copying your voices, sounds and settings ...';
    if not Exec(ExpandConstant('{app}\runtime\{#Runtime}\python.exe'),
                '-m app.takeover --from "' + RemoveBackslashUnlessRoot(OldPage.Values[0]) + '"',
                ExpandConstant('{app}\versions\{#Program}'), SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
      SuppressibleMsgBox('Your voices, sounds and settings could not be copied. Hellrider starts without them; the old folder is as it was.',
        mbError, MB_OK, IDOK);
  end;
  // what started an older Hellrider starts this one, before anything can boot the old one again (app/leftovers.py)
  WizardForm.StatusLabel.Caption := 'Tidying up after older versions ...';
  Exec(ExpandConstant('{app}\runtime\{#Runtime}\python.exe'), '-m app.leftovers',
       ExpandConstant('{app}\versions\{#Program}'), SW_HIDE, ewWaitUntilTerminated, Code);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and DirExists(ExpandConstant('{app}\data')) then
    if SuppressibleMsgBox('Delete the voices, sounds and settings of {#Name} as well?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(ExpandConstant('{app}'), True, True, True);
end;
