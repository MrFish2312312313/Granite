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
; the app's own dark look; the pictures come from scripts\wizard_art.py
WizardStyle=modern dark hidebevels
WizardBackColor=#17181b
WizardImageFile=art\side.png
WizardImageBackColor=#17181b
WizardSmallImageFile=art\logo.png
WizardSmallImageBackColor=#17181b
CloseApplications=yes

[Messages]
WelcomeLabel1=Welcome to Granite
WelcomeLabel2=Run a 35B AI model on your own graphics card. Nothing you type leaves your PC.%n%nSetup takes about a minute. After that, you download a model inside the app (34 GB).
FinishedHeadingLabel=Granite is ready
FinishedLabelNoIcons=Open Granite, go to Models and download one to start chatting.
FinishedLabel=Open Granite, go to Models and download one to start chatting.
ClickFinish=

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"

[Files]
Source: "art\chat.png"; Flags: dontcopy noencryption
Source: "art\memory.png"; Flags: dontcopy noencryption
Source: "art\settings.png"; Flags: dontcopy noencryption
#ifdef Web
; PartsVersion: the release whose parts are used. An update that only changes the app keeps the last one's big files
#ifndef PartsVersion
  #define PartsVersion Version
#endif
; downloaded and checked before anything is installed; only the engine for the card in this PC
#define Part(str Piece, str Sum, str Size, str Extra) \
  'Source: "' + BaseUrl + '/granite-' + PartsVersion + '-windows-' + Piece + '"; DestName: "' + Piece + '"; DestDir: "{app}"; Hash: "' + Sum + \
  '"; ExternalSize: ' + Size + '; Flags: external download extractarchive recursesubdirs createallsubdirs ignoreversion' + Extra
#emit Part("app.zip", AppHash, AppSize, "")
#emit Part("cublas.7z", CublasHash, CublasSize, "")
#emit Part("rtx40.7z", Rtx40Hash, Rtx40Size, "; Check: WantsEngine('8.9')")
#emit Part("rtx50.7z", Rtx50Hash, Rtx50Size, "; Check: WantsEngine('12.0')")
#if PartsVersion != Version
; the app itself, over the older copy in app.zip
Source: "{#Stage}\granite\*"; DestDir: "{app}\granite"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Stage}\ui\*"; DestDir: "{app}\ui"; Flags: recursesubdirs createallsubdirs ignoreversion
#endif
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
  Slides: array [0..2] of TBitmapImage;
  Caption: TNewStaticText;
  Slide: Integer;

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

{ Pictures of the app to look at while it downloads and installs. }
function SlideText(I: Integer): String;
begin
  case I of
    0: Result := 'Chat with a model that runs on your own PC.';
    1: Result := 'See which parts of the model sit in VRAM and which in RAM.';
  else
    Result := 'Playing a game? Gaming mode holds the model to about 4 GB of VRAM.';
  end;
end;

procedure ShowSlide(I: Integer);
var
  N: Integer;
begin
  Slide := I;
  for N := 0 to 2 do Slides[N].Visible := N = I;
  Caption.Caption := SlideText(I);
  Slides[I].Repaint();                          // a big file keeps setup too busy to paint by itself
  Caption.Repaint();
end;

{ Move the pictures to a page, under the progress bar at Top. }
procedure PlaceSlides(Page: TNewNotebookPage; Top: Integer);
var
  I, W, H: Integer;
begin
  H := Page.Height - Top - ScaleY(30);
  W := H * 1180 div 519;
  if W > Page.Width then begin
    W := Page.Width;
    H := W * 519 div 1180;
  end;
  for I := 0 to 2 do begin
    Slides[I].Parent := Page;
    Slides[I].SetBounds(0, Top, W, H);
  end;
  Caption.Parent := Page;
  Caption.SetBounds(0, Top + H + ScaleY(8), Page.Width, ScaleY(18));
  ShowSlide(Slide);
end;

procedure MakeSlides();
var
  I: Integer;
  Name: String;
begin
  Caption := TNewStaticText.Create(WizardForm);
  for I := 0 to 2 do begin
    case I of
      0: Name := 'chat.png';
      1: Name := 'memory.png';
    else
      Name := 'settings.png';
    end;
    ExtractTemporaryFile(Name);
    Slides[I] := TBitmapImage.Create(WizardForm);
    Slides[I].PngImage.LoadFromFile(ExpandConstant('{tmp}\') + Name);
    Slides[I].Stretch := True;
  end;
  PlaceSlides(WizardForm.InstallingPage, WizardForm.ProgressGauge.Top + WizardForm.ProgressGauge.Height + ScaleY(20));
  ShowSlide(0);
end;

procedure CurPageChanged(Page: Integer);
var
  Under: Integer;
begin
  if WizardSilent() then exit;
  Under := WizardForm.ProgressGauge.Top + WizardForm.ProgressGauge.Height;
  if Page > ModelsPage.ID then                  // Setup's own download page comes after the last page made here
    PlaceSlides(WizardForm.InnerNotebook.ActivePage, Under + ScaleY(44))
  else if Page = wpInstalling then
    PlaceSlides(WizardForm.InstallingPage, Under + ScaleY(20));
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
var
  I: Integer;
begin
  if (MaxProgress <= 0) or WizardSilent() then exit;
  I := CurProgress div (MaxProgress div 3 + 1);
  if I > 2 then I := 2;
  if I <> Slide then ShowSlide(I);
end;

procedure InitializeWizard();
begin
  if not WizardSilent() then MakeSlides();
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
