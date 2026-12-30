; The Granite setup wizard (Inno Setup 7). Built by scripts\package.ps1, which passes Version, Stage and Out.
#ifndef Version
  #define Version "0.0.0"
#endif
[Setup]
AppId={{6E0B7C1E-3B0F-4B6B-9C53-7D0B0A6E4F21}
AppName=Granite
AppVersion={#Version}
AppVerName=Granite {#Version}
AppPublisher=Granite
DefaultDirName={autopf}\Granite
DefaultGroupName=Granite
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.18362
LicenseFile={#Stage}\LICENSE
OutputDir={#Out}
OutputBaseFilename=Granite-Setup-{#Version}
SetupIconFile={#Stage}\granite.ico
UninstallDisplayIcon={app}\Granite.exe
UninstallDisplayName=Granite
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
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Granite"; Filename: "{app}\Granite.exe"
Name: "{autodesktop}\Granite"; Filename: "{app}\Granite.exe"; Tasks: desktopicon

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

{ The card's CUDA capability from the driver's own tool; '' when there is no NVIDIA driver. }
function GpuLine(): String;
var
  Code: Integer;
  Lines: TArrayOfString;
  Tmp: String;
begin
  Result := '';
  Tmp := ExpandConstant('{tmp}\gpu.txt');
  if Exec(ExpandConstant('{cmd}'), '/c nvidia-smi --query-gpu=compute_cap,name --format=csv,noheader > "' + Tmp + '"', '', SW_HIDE, ewWaitUntilTerminated, Code)
     and (Code = 0) and LoadStringsFromFile(Tmp, Lines) and (GetArrayLength(Lines) > 0) then
    Result := Trim(Lines[0]);
end;

function InitializeSetup(): Boolean;
var
  Gpu: String;
begin
  Result := True;
  if WizardSilent() then exit;
  Gpu := GpuLine();
  if Gpu = '' then
    Result := MsgBox('No NVIDIA graphics driver was found.' + #13#10 + #13#10 + 'Granite needs a GeForce RTX 40 or RTX 50 card with its driver installed. Install anyway?', mbConfirmation, MB_YESNO) = IDYES
  else if (Pos('8.9', Gpu) <> 1) and (Pos('12.0', Gpu) <> 1) then
    Result := MsgBox('Found: ' + Gpu + #13#10 + #13#10 + 'Granite only runs on GeForce RTX 40 and RTX 50 cards. Install anyway?', mbConfirmation, MB_YESNO) = IDYES;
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
