; SPDX-License-Identifier: AGPL-3.0-only
; Windows installer for Coda Assistive (Inno Setup 6). Build it with packaging\build-installer.ps1.
; It installs for the current user only, so Windows does not ask for an administrator.

#ifndef AppId
  #define AppId "{{D8D85557-8444-47F3-A7BA-04147A02BEFC}"
#endif
#ifndef AppName
  #define AppName "Coda Assistive"
#endif

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=The HensStuff Co
AppPublisherURL=https://github.com/TheHensStuffCo/coda-assistive
AppSupportURL=https://github.com/TheHensStuffCo/coda-assistive
AppUpdatesURL=https://github.com/TheHensStuffCo/coda-assistive/releases
VersionInfoVersion={#AppVersion}
; Per user: %LOCALAPPDATA%\Programs\Coda Assistive
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; As few pages as possible: one page with the Install button, then the finish page.
WizardStyle=modern
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
; The program holds this mutex while it runs (coda_assistive_entry.py), so an update or
; uninstall asks the person to close Coda first.
AppMutex=CodaAssistiveRunning
SetupMutex=CodaAssistiveSetup
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\CodaAssistive.exe
; The uninstaller is signed before the installer is built (see CODE_SIGNING_POLICY.md).
SignedUninstaller=yes
SignedUninstallerDir={#UninstallerDir}
OutputDir={#OutputDir}
OutputBaseFilename=CodaAssistive-setup-unsigned
; The program is already compressed.
Compression=lzma2/fast
SolidCompression=no

[Tasks]
Name: desktopicon; Description: "Put a {#AppName} icon on the desktop"

[Files]
Source: "{#ProgramExe}"; DestDir: "{app}"; DestName: "CodaAssistive.exe"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\CodaAssistive.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\CodaAssistive.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CodaAssistive.exe"; Description: "Start {#AppName} now"; Flags: postinstall nowait skipifsilent

[Code]
procedure RemoveSpeechModel(Name: String);
begin
  DelTree(ExpandConstant('{%USERPROFILE}\.cache\huggingface\hub\models--Systran--faster-whisper-') + Name, True, True, True);
end;

// Settings and the speech model stay unless the person asks to remove them.
// A silent uninstall keeps them.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep <> usPostUninstall then
    Exit;
  if SuppressibleMsgBox('Also remove your Coda settings and the speech model it downloaded?' + #13#10#13#10 +
      'Choose No if you plan to install Coda again, or if another program uses the same speech model.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
  begin
    DelTree(ExpandConstant('{userappdata}\CodaAssistive'), True, True, True);
    RemoveSpeechModel('tiny.en');
    RemoveSpeechModel('base.en');
    RemoveSpeechModel('small.en');
    RemoveSpeechModel('medium.en');
  end;
end;
