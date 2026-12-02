; SoundDeck Inno Setup 脚本 — 安装包 / 开机自启 / 桌面图标
; 编译：ISCC.exe installer.iss  →  dist\SoundDeck-Setup-<版本>.exe
#define Version "1.2.2"
#define AppName "SoundDeck"
#define AppExe "SoundDeck.exe"
#define AppPublisher "zlwzk"
#define AppURL "https://github.com/zlwzk/sounddeck"

[Setup]
AppId={{B6F4B3E2-5D0A-4F2C-9E7A-1C2D3E4F5A6B}
AppName={#AppName}
AppVersion={#Version}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename={#AppName}-Setup-{#Version}
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern dark
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
; 用户数据（声音库 / 设置）留在 %APPDATA%\SoundDeck，卸载时不删除
CloseApplications=yes
RestartApplications=no

ShowLanguageDialog=yes

[Languages]
; 简体中文为社区翻译（kira-96/Inno-Setup-Chinese-Simplified-Translation），随仓库分发
Name: "chinesesimp"; MessagesFile: "installer\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "{code:AutostartDesc}"; GroupDescription: "{code:OtherTasks}"; Flags: unchecked

[Files]
; 目录版（启动无需解压）；dist\SoundDeck\ 由 PyInstaller 的 COLLECT 产出
Source: "dist\SoundDeck\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#StringChange(AppName, '&', '&&')}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; 开机自启（静默启动到托盘，不开窗口）
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#AppName}"; ValueData: """{app}\{#AppExe}"" --silent"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "{code:LaunchDesc}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; 卸载前退出正在运行的实例（含托盘）
Filename: "{cmd}"; Parameters: "/c taskkill /IM {#AppExe} /F"; Flags: runhidden; RunOnceId: "KillSoundDeck"

[Code]
function AutostartDesc(Param: string): string;
begin
  if ActiveLanguage = 'chinesesimp' then
    Result := '开机自动启动 SoundDeck（静默到托盘）'
  else
    Result := 'Start SoundDeck automatically when Windows starts (silent, tray only)';
end;

function OtherTasks(Param: string): string;
begin
  if ActiveLanguage = 'chinesesimp' then Result := '其他任务：' else Result := 'Other tasks:';
end;

function LaunchDesc(Param: string): string;
begin
  if ActiveLanguage = 'chinesesimp' then Result := '立即运行 SoundDeck' else Result := 'Launch SoundDeck';
end;

function InitializeSetup(): Boolean;
begin
  Result := True;
end;
