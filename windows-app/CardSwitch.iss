; CardSwitch proper Windows installer. Python script kahin nahi dikhta,
; ek hi CardSwitch.exe install hota hai jo tray me chalta hai.
#define MyAppName "CardSwitch"
#define MyAppVersion "2.3.0"
#define MyAppPublisher "Codeair Software Solutions"
#define MyAppExeName "CardSwitch.exe"

[Setup]
AppId={{8F3A2C41-6B7D-4E2A-9C51-CARDSWITCH01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=CardSwitchSetup
SetupIconFile=icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Desktop par shortcut banao"; GroupDescription: "Shortcut:"
Name: "autostart"; Description: "Windows ke saath chalu karo"; GroupDescription: "Chalu:"

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#MyAppName}"; ValueData: """{app}\{#MyAppExeName}"" --tray"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
; Firewall: app aur teeno port allow, taaki phone jud sake.
Filename: "netsh"; Parameters: "advfirewall firewall add rule name=""CardSwitch"" dir=in action=allow program=""{app}\{#MyAppExeName}"" enable=yes profile=any"; Flags: runhidden waituntilterminated
Filename: "netsh"; Parameters: "advfirewall firewall add rule name=""CardSwitch Ports"" dir=in action=allow protocol=TCP localport=8765,8766,8770 enable=yes profile=any"; Flags: runhidden waituntilterminated
Filename: "{app}\{#MyAppExeName}"; Parameters: "--tray"; Description: "CardSwitch chalu karo"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "taskkill"; Parameters: "/IM {#MyAppExeName} /F"; Flags: runhidden waituntilterminated; RunOnceId: "KillCardSwitch"
Filename: "netsh"; Parameters: "advfirewall firewall delete rule name=""CardSwitch"""; Flags: runhidden waituntilterminated; RunOnceId: "DelFwApp"
Filename: "netsh"; Parameters: "advfirewall firewall delete rule name=""CardSwitch Ports"""; Flags: runhidden waituntilterminated; RunOnceId: "DelFwPorts"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  { Purani copy chal rahi ho to band karo, file lock na lage. }
  Exec('taskkill.exe', '/IM {#MyAppExeName} /F', '', SW_HIDE,
    ewWaitUntilTerminated, ResultCode);
  Result := '';
end;
