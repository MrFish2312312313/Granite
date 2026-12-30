; The Granite setup wizard (Inno Setup 7). Built by scripts\package.ps1, which passes Version, Stage and Out, and for the
; small wizard Web, BaseUrl and each part's checksum and size. Without Web everything is inside the wizard.
#ifndef Version
  #define Version "0.0.0"
#endif
; a trial wizard can take another name and id, so it leaves a real install alone
#ifndef Name
  #define Name "Granite"
  #define Id "{{6E0B7C1E-3B0F-4B6B-9C53-7D0B0A6E4F21}"
#endif
[Setup]
AppId={#Id}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version}
AppPublisher=Granite
DefaultDirName={autopf}\{#Name}
DefaultGroupName={#Name}
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.18362
LicenseFile={#Stage}\LICENSE
OutputDir={#Out}
#ifdef Web
OutputBaseFilename=Granite-Setup
ArchiveExtraction=full
#else
OutputBaseFilename=Granite-Setup-{#Version}-offline
#endif
SetupIconFile={#Stage}\granite.ico
UninstallDisplayIcon={app}\Granite.exe
UninstallDisplayName={#Name}
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern dynamic
CloseApplications=yes

[Messages]
WelcomeLabel2=This installs [name/ver].%n%nGranite runs large language models on one GeForce RTX 40 or RTX 50 card, and keeps memory free for your other programs.%n%nModels are separate: you can download one inside the app (about 34 GB).

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"

[Files]
#ifdef Web
; downloaded and checked before anything is installed; only the engine for the card in this PC
#define Part(str Piece, str Sum, str Size, str Extra) \
  'Source: "' + BaseUrl + '/granite-' + Version + '-windows-' + Piece + '"; DestName: "' + Piece + '"; DestDir: "{app}"; Hash: "' + Sum + \
  '"; ExternalSize: ' + Size + '; Flags: external download extractarchive recursesubdirs createallsubdirs ignoreversion' + Extra
#emit Part("app.zip", AppHash, AppSize, "")
#emit Part("cublas.7z", CublasHash, CublasSize, "")
#emit Part("rtx40.7z", Rtx40Hash, Rtx40Size, "; Check: WantsEngine('8.9')")
#emit Part("rtx50.7z", Rtx50Hash, Rtx50Size, "; Check: WantsEngine('12.0')")
#else
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
#endif

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\Granite.exe"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\Granite.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Granite.exe"; Description: "Open Granite"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; what the app writes inside its own folder; models and settings are the user's and stay
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\granite"
Type: filesandordirs; Name: "{app}\engine"
Type: filesandordirs; Name: "{app}\engine-rtx50"

[Code]
var
  ModelsPage: TInputDirWizardPage;
  Card: String;

{ The card's CUDA capability from the driver's own tool; '' when there is no NVIDIA driver. }
function GpuLine(): String;
var
  Code: Integer;
  Reply: TExecOutput;
  Tool: String;
begin
  Result := '';
  Tool := ExpandConstant('{sysnative}\nvidia-smi.exe');      // sys can be the 32-bit folder, which has no such tool
  try
    if ExecAndCaptureOutput(Tool, '--query-gpu=compute_cap,name --format=csv,noheader', '', SW_HIDE, ewWaitUntilTerminated, Code, Reply)
       and (Code = 0) and (GetArrayLength(Reply.StdOut) > 0) then
      Result := Trim(Reply.StdOut[0])
    else
      Log('nvidia-smi: result ' + IntToStr(Code) + ', ' + SysErrorMessage(Code));
  except
    Log('nvidia-smi: ' + GetExceptionMessage);
  end;
  Log('Graphics card: ' + Result);
end;

function InitializeSetup(): Boolean;
var
  Gpu: String;
begin
  Result := True;
  Gpu := GpuLine();
  Card := Gpu;
  if WizardSilent() then exit;
  if Gpu = '' then
    Result := MsgBox('No NVIDIA graphics driver was found.' + #13#10 + #13#10 + 'Granite needs a GeForce RTX 40 or RTX 50 card with its driver installed. Install anyway?', mbConfirmation, MB_YESNO) = IDYES
  else if (Pos('8.9', Gpu) <> 1) and (Pos('12.0', Gpu) <> 1) then
    Result := MsgBox('Found: ' + Gpu + #13#10 + #13#10 + 'Granite only runs on GeForce RTX 40 and RTX 50 cards. Install anyway?', mbConfirmation, MB_YESNO) = IDYES;
end;

{ One engine is enough for a known card. Without one, take both, so the install works whichever card goes in. }
function WantsEngine(Generation: String): Boolean;
begin
  Result := (Pos(Generation, Card) = 1) or ((Pos('8.9', Card) <> 1) and (Pos('12.0', Card) <> 1));
end;

procedure InitializeWizard();
begin
  ModelsPage := CreateInputDirPage(wpSelectDir, 'Models folder', 'Where should Granite keep its models?',
    'A model is about 34 GB. Pick a fast SSD, and avoid folders that OneDrive or another cloud service syncs.', False, 'GraniteModels');
  ModelsPage.Add('');
  ModelsPage.Values[0] := ExpandConstant('{sd}\GraniteModels');
end;

{ First install only: an existing settings file already holds the user's choice. }
procedure CurStepChanged(Step: TSetupStep);
var
  Dir, Folder: String;
begin
  if Step <> ssPostInstall then exit;
  Dir := ExpandConstant('{localappdata}\Granite');
  if FileExists(Dir + '\settings.json') then exit;
  Folder := ModelsPage.Values[0];
  StringChangeEx(Folder, '\', '\\', True);
  if ForceDirectories(Dir) then
    SaveStringsToUTF8FileWithoutBOM(Dir + '\settings.json', ['{"models_dir": "' + Folder + '"}'], False);
end;
