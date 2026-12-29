#ifndef PayloadDir
  #error PayloadDir must point to the verified installer staging directory
#endif
#ifndef AppBuildVersion
  #define AppBuildVersion "1.0.3.3"
#endif
#ifndef OutputDir
  #error OutputDir must be specified
#endif
#ifndef MinRuntimeMS
  #define MinRuntimeMS 917504
  #define MinRuntimeLS 0
#endif

[Setup]
AppId={{6B50E142-301B-44EC-BC63-D504278DA21D}
AppName=Sweety Assistant
AppVersion={#AppBuildVersion}
AppVerName=Sweety Assistant {#AppBuildVersion}
AppPublisher=Sweety
DefaultDirName={localappdata}\Programs\Sweety
DefaultGroupName=Sweety
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0
OutputDir={#OutputDir}
#ifdef Lite
OutputBaseFilename=Sweety-Setup-Lite
#else
OutputBaseFilename=Sweety-Setup
#endif
#ifdef GitHubRelease
DiskSpanning=yes
DiskSliceSize=1500000000
#endif
Compression=zip/6
SolidCompression=no
WizardStyle=modern
SetupIconFile={#PayloadDir}\app\_internal\max_assistant\assets\sweety.ico
UninstallDisplayIcon={app}\Sweety-Assistant.exe
AppMutex=Local\MaxELAssistant.Instance.v1
SetupMutex=Local\Sweety.Installer.v1
CloseApplications=no
RestartApplications=no
AllowNoIcons=yes
DisableProgramGroupPage=yes
InfoBeforeFile=BEFORE-INSTALL.txt
InfoAfterFile=AFTER-INSTALL.txt
Uninstallable=yes

[Types]
#ifndef Lite
Name: "full"; Description: "Full assistant with offline Hindi/English speech and offline AI"
#endif
Name: "compact"; Description: "Voice assistant for Gemini Live (offline chat model excluded)"
Name: "custom"; Description: "Custom installation"; Flags: iscustom

[Components]
#ifdef Lite
Name: "core"; Description: "Sweety application"; Types: compact custom; Flags: fixed
Name: "speech"; Description: "Offline Hindi/English speech recognition"; Types: compact custom; Flags: fixed
#else
Name: "core"; Description: "Sweety application"; Types: full compact custom; Flags: fixed
Name: "speech"; Description: "Offline Hindi/English speech recognition"; Types: full compact custom; Flags: fixed
#endif
#ifndef Lite
Name: "brain"; Description: "Offline conversation model (about 2.4 GB)"; Types: full
#endif

[Tasks]
Name: "desktopicon"; Description: "Create a Desktop shortcut"
Name: "startup"; Description: "Start Sweety in the background after Windows sign-in"; Flags: unchecked
Name: "wakeword"; Description: "Enable local microphone listening for Hey Sweety on a fresh profile"; Flags: unchecked

[Files]
Source: "{#PayloadDir}\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: core
Source: "{#PayloadDir}\speech\*"; DestDir: "{app}\speech"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: speech
#ifndef Lite
Source: "{#PayloadDir}\brain\assistant.gguf"; DestDir: "{app}\brain"; Flags: ignoreversion nocompression; Components: brain
Source: "{#PayloadDir}\brain\*"; Excludes: "assistant.gguf"; DestDir: "{app}\brain"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: brain
#endif
Source: "{#PayloadDir}\redist\VC_redist.x64.exe"; Flags: dontcopy
Source: "{#PayloadDir}\INSTALL-README.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PayloadDir}\THIRD-PARTY-NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PayloadDir}\PAYLOAD-MANIFEST.json"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Sweety Assistant"; Filename: "{app}\Sweety-Assistant.exe"; WorkingDir: "{app}"; IconFilename: "{app}\_internal\max_assistant\assets\sweety.ico"; AppUserModelID: "Sweety.Assistant.Desktop"
Name: "{group}\Uninstall Sweety"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Sweety Assistant"; Filename: "{app}\Sweety-Assistant.exe"; WorkingDir: "{app}"; Tasks: desktopicon; IconFilename: "{app}\_internal\max_assistant\assets\sweety.ico"; AppUserModelID: "Sweety.Assistant.Desktop"
Name: "{userstartup}\Sweety Assistant"; Filename: "{app}\Sweety-Assistant.exe"; Parameters: "--background"; WorkingDir: "{app}"; Tasks: startup; IconFilename: "{app}\_internal\max_assistant\assets\sweety.ico"; AppUserModelID: "Sweety.Assistant.Desktop"

[Run]
Filename: "{app}\Sweety-Assistant.exe"; WorkingDir: "{app}"; Description: "Open Sweety to check microphone and configure optional Gemini Live"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\Sweety-Assistant.exe"; Parameters: "--startup cleanup"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated; RunOnceId: "SweetyOwnedStartup"

[Code]
var
  RuntimeRestart: Boolean;
  PermissionPage: TInputOptionWizardPage;
  ReviewPermissions: TNewCheckBox;
  HasSavedProfile: Boolean;

procedure ReviewPermissionClick(Sender: TObject);
begin
  PermissionPage.CheckListBox.Enabled := (not HasSavedProfile) or ReviewPermissions.Checked;
end;

procedure InitializeWizard;
begin
  HasSavedProfile := FileExists(AddBackslash(GetEnv('USERPROFILE')) + '.sweety\settings.json');
  PermissionPage := CreateInputOptionPage(wpSelectTasks, 'Sweety permissions / Aapki choice',
    'Choose what Sweety may use. Unchecked choices stay blocked.',
    'Mic/camera Windows privacy access must be allowed by you in Windows Settings. AI cloud mode sends requested data to Google. No account passwords or API keys are requested here.', False, True);
  PermissionPage.Add('Microphone / voice input');
  PermissionPage.Add('App launch, keyboard and mouse automation');
  PermissionPage.Add('File / folder tools in the chosen workspace');
  PermissionPage.Add('Screen reading, OCR and screenshots');
  PermissionPage.Add('Camera scene analysis (requires AI below)');
  PermissionPage.Add('WhatsApp chats, messages and calls (requires app control)');
  PermissionPage.Add('Email drafts / send using your configured account');
  PermissionPage.Add('Chrome search, web pages and tab controls');
  PermissionPage.Add('PC controls: volume, brightness, power and reminders');
  PermissionPage.Add('Read visible Windows notification banners');
  PermissionPage.Add('AI chat / cloud tools (Gemini needs your key and Internet)');
  PermissionPage.Add('Save conversation memory on this laptop');
  PermissionPage.Add('PowerShell command execution (advanced)');
  ReviewPermissions := TNewCheckBox.Create(WizardForm);
  ReviewPermissions.Parent := PermissionPage.Surface;
  ReviewPermissions.Caption := 'Review / replace saved permissions on this update';
  ReviewPermissions.SetBounds(0, PermissionPage.SurfaceHeight - ScaleY(25), PermissionPage.SurfaceWidth, ScaleY(25));
  ReviewPermissions.Checked := not HasSavedProfile;
  ReviewPermissions.Enabled := HasSavedProfile;
  ReviewPermissions.OnClick := @ReviewPermissionClick;
  PermissionPage.CheckListBox.Enabled := not HasSavedProfile;
  if not HasSavedProfile then ReviewPermissions.Caption := 'Save the permission choices selected above';
  PermissionPage.CheckListBox.Height := PermissionPage.CheckListBox.Height - ScaleY(30);
  if HasSavedProfile then
    PermissionPage.SubCaptionLabel.Caption := 'Saved choices are preserved unless you select Review / replace below.';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID <> PermissionPage.ID) or (HasSavedProfile and not ReviewPermissions.Checked) then exit;
  if WizardIsTaskSelected('wakeword') and not PermissionPage.Values[0] then begin
    MsgBox('Hey Sweety ke liye Microphone allow karein, ya previous page par wake listening uncheck karein.', mbInformation, MB_OK);
    Result := False;
  end;
  if PermissionPage.Values[4] and not PermissionPage.Values[10] then begin
    MsgBox('Camera scene analysis needs AI permission. Select AI, or uncheck camera.', mbInformation, MB_OK);
    Result := False;
  end;
  if PermissionPage.Values[5] and not PermissionPage.Values[1] then begin
    MsgBox('WhatsApp automation needs app / keyboard control. Select app control, or uncheck WhatsApp.', mbInformation, MB_OK);
    Result := False;
  end;
end;

function PermissionChoices: String;
var
  I: Integer;
  Names: array of String;
begin
  Names := ['microphone','apps','files','screen','camera','whatsapp','email','browser','system','notifications','ai','memory','shell'];
  Result := '';
  for I := 0 to GetArrayLength(Names)-1 do
    if PermissionPage.Values[I] then begin
      if Result <> '' then Result := Result + ',';
      Result := Result + '"' + Names[I] + '"';
    end;
end;

function RuntimeNeeded: Boolean;
var
  MS, LS: Cardinal;
begin
  Result := True;
  if not FileExists(ExpandConstant('{sys}\vcomp140.dll')) then exit;
  if not GetVersionNumbers(ExpandConstant('{sys}\msvcp140.dll'), MS, LS) then exit;
  Result := (MS < {#MinRuntimeMS}) or ((MS = {#MinRuntimeMS}) and (LS < {#MinRuntimeLS}));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  if not RuntimeNeeded then exit;
  ExtractTemporaryFile('VC_redist.x64.exe');
  if not ShellExec('runas', ExpandConstant('{tmp}\VC_redist.x64.exe'),
    '/install /passive /norestart', ExpandConstant('{tmp}'), SW_SHOWNORMAL,
    ewWaitUntilTerminated, Code) then begin
    Result := 'Microsoft Visual C++ runtime installation was not completed. Windows may require administrator approval.';
    exit;
  end;
  if (Code <> 0) and (Code <> 3010) and (Code <> 1638) then begin
    Result := Format('Microsoft runtime setup failed (code %d). Restart Windows if requested, then run Sweety Setup again.', [Code]);
    exit;
  end;
  if RuntimeNeeded then begin
    Result := 'Required Microsoft runtime files are still unavailable. Restart Windows, then run Sweety Setup again.';
    exit;
  end;
  RuntimeRestart := Code = 3010;
  NeedsRestart := RuntimeRestart;
end;

function NeedRestart: Boolean;
begin
  Result := RuntimeRestart;
end;

function InitializeParameters(Param: String): String;
var
  ConsentFile, ConsentJSON, ReplaceChoice: String;
begin
  Result := '--initialize-profile';
  if WizardIsTaskSelected('wakeword') then Result := Result + ' --enable-wake';
  if not HasSavedProfile or ReviewPermissions.Checked then begin
    ReplaceChoice := 'false';
    if HasSavedProfile then ReplaceChoice := 'true';
    ConsentJSON := '{"version":1,"choices":[' + PermissionChoices + '],"replace_existing":' + ReplaceChoice + '}';
    ConsentFile := ExpandConstant('{tmp}\sweety-install-permissions.json');
    if not SaveStringToFile(ConsentFile, ConsentJSON, False) then RaiseException('Permission choices could not be saved.');
    Result := Result + ' --install-permissions "' + ConsentFile + '"';
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if CurStep = ssPostInstall then begin
    if not Exec(ExpandConstant('{app}\Sweety-Assistant.exe'), InitializeParameters(''),
      ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) then
      RaiseException('Sweety could not prepare this user profile. Run Setup again.');
    if Code <> 0 then
      RaiseException('Sweety profile initialization failed. Existing personal data was not reset.');
    Log('User profile initialized or preserved. Personal data is outside the application folder.');
    if WizardIsTaskSelected('startup') then begin
      if Exec(ExpandConstant('{app}\Sweety-Assistant.exe'), '--startup enable',
        ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) then begin
        if Code = 0 then Log('Current-user logon task enabled; legacy duplicate startup shortcut removed.')
        else Log('Logon task unavailable; selected Startup-folder shortcut remains as fallback.');
      end;
    end else begin
      Exec(ExpandConstant('{app}\Sweety-Assistant.exe'), '--startup cleanup',
        ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code);
    end;
  end;
end;
