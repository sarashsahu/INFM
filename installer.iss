#define MyAppName "INFM"
#define MyAppVersion "3.0"
#define MyAppPublisher "Sarash Sahu"
#define MyAppEmail "mailto:sarashsahu.me@gmail.com"
#define MyAppExeName "INFM.exe"
#define MyAppId "{B4A1D7E2-9F3C-4E12-8A45-7C2E9D401A01}"

[Setup]
AppId={{B4A1D7E2-9F3C-4E12-8A45-7C2E9D401A01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppEmail}
AppSupportURL={#MyAppEmail}
AppUpdatesURL=https://github.com/sarashsahu/infmouse-mousemover/releases
AppCopyright=Copyright (C) 2026 {#MyAppPublisher}
LicenseFile=LICENSE.txt
VersionInfoVersion=3.0.0.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} Installer
VersionInfoCopyright=Copyright (C) 2026 {#MyAppPublisher}
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion=3.0.0.0
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=app setup
OutputBaseFilename=INFMSetup
SetupIconFile=InfMouse.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern dark
WizardBackColor=#111110
WizardImageBackColor=#111110
WizardSmallImageBackColor=#2b2b2b
WizardImageStretch=yes
WizardImageFile=assets\wizard_banner.png
WizardSmallImageFile=assets\logo.png
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startup"; Description: "Start {#MyAppName} automatically when Windows starts"; GroupDescription: "Startup:"

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#MyAppName}"; ValueData: """{app}\{#MyAppExeName}"" --minimized"; Flags: uninsdeletevalue; Tasks: startup

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM {#MyAppExeName}"; Flags: runhidden; RunOnceId: "KillINFMOnUninstall"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Messages]
WelcomeLabel1=Welcome to INFM
WelcomeLabel2=This installs INFM v{#MyAppVersion} on your PC — keeps you awake only when you step away, with live escape stats and zero clutter.%n%nClick Next to continue.
SelectTasksDesc=Pick your shortcuts and startup preference.
SelectTasksLabel2=Choose what Setup should set up while installing INFM, then click Next.
FinishedHeadingLabel=INFM is ready to go
FinishedLabel=INFM v{#MyAppVersion} is installed. Close the window anytime to tuck it into the system tray.%n%nFeedback or ideas: sarashsahu.me@gmail.com

[Code]
procedure FeedbackLinkClick(Sender: TObject);
var
  ErrorCode: Integer;
begin
  ShellExec('open', 'mailto:sarashsahu.me@gmail.com?subject=INFM%20v{#MyAppVersion}%20Feedback', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
end;

procedure InitializeWizard();
var
  HeaderBg, PageBg, InkCol, MutedCol: TColor;
  FeedbackLink: TNewStaticText;
begin
  PageBg := $00101111;   { #111110 matte obsidian }
  HeaderBg := $002B2B2B; { #2b2b2b exact Inno Setup modern dark MainPanel }
  InkCol := $00EAF1F4;   { #f4f1ea warm bone }
  MutedCol := $008E8B82; { warm muted stone }

  WizardForm.Color := PageBg;
  WizardForm.MainPanel.Color := HeaderBg;

  { Blend transparent logo seamlessly into modern dark header band (#2b2b2b). }
  WizardForm.WizardSmallBitmapImage.Stretch := True;
  WizardForm.WizardSmallBitmapImage.BackColor := HeaderBg;
  WizardForm.WizardSmallBitmapImage.Width := ScaleX(42);
  WizardForm.WizardSmallBitmapImage.Height := ScaleY(42);
  WizardForm.WizardSmallBitmapImage.Top := (WizardForm.MainPanel.Height - WizardForm.WizardSmallBitmapImage.Height) div 2;
  WizardForm.WizardSmallBitmapImage.Left := WizardForm.MainPanel.Width - WizardForm.WizardSmallBitmapImage.Width - ScaleX(18);

  { Add clean top/left padding so header text never touches the titlebar. }
  WizardForm.PageNameLabel.Font.Color := InkCol;
  WizardForm.PageNameLabel.Left := ScaleX(24);
  WizardForm.PageNameLabel.Top := ScaleY(11);
  WizardForm.PageNameLabel.Width := WizardForm.WizardSmallBitmapImage.Left - ScaleX(32);

  WizardForm.PageDescriptionLabel.Font.Color := MutedCol;
  WizardForm.PageDescriptionLabel.Left := ScaleX(24);
  WizardForm.PageDescriptionLabel.Top := ScaleY(31);
  WizardForm.PageDescriptionLabel.Width := WizardForm.WizardSmallBitmapImage.Left - ScaleX(32);

  WizardForm.WelcomeLabel1.Font.Color := InkCol;
  WizardForm.WelcomeLabel2.Font.Color := MutedCol;
  WizardForm.FinishedHeadingLabel.Font.Color := InkCol;
  WizardForm.FinishedLabel.Font.Color := MutedCol;

  { Subtle clickable feedback link in the bottom-left footer across all steps. }
  FeedbackLink := TNewStaticText.Create(WizardForm);
  FeedbackLink.Parent := WizardForm;
  FeedbackLink.Caption := 'Feedback: sarashsahu.me@gmail.com';
  FeedbackLink.Cursor := crHand;
  FeedbackLink.Font.Color := MutedCol;
  FeedbackLink.Font.Size := 8;
  FeedbackLink.Left := ScaleX(16);
  FeedbackLink.Top := WizardForm.CancelButton.Top + (WizardForm.CancelButton.Height - FeedbackLink.Height) div 2;
  FeedbackLink.OnClick := @FeedbackLinkClick;
end;

function GetPreviousUninstallCmd(): String;
var
  UninstallKey: String;
  Cmd: String;
begin
  Result := '';
  UninstallKey := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#MyAppId}_is1';
  if not RegQueryStringValue(HKCU, UninstallKey, 'UninstallString', Cmd) then
    RegQueryStringValue(HKLM, UninstallKey, 'UninstallString', Cmd);
  Result := RemoveQuotes(Trim(Cmd));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  PrevUninstaller: String;
begin
  Result := '';
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#MyAppExeName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM InfMouse.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(250);

  PrevUninstaller := GetPreviousUninstallCmd();
  if (PrevUninstaller <> '') and FileExists(PrevUninstaller) then
  begin
    Exec(PrevUninstaller, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Sleep(300);
  end;
end;
