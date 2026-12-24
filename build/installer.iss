; -*- coding: utf-8 -*-
; 数据工坊 —— Inno Setup 安装脚本
;
; 交付形态：单个 setup.exe（LZMA2 压缩），安装后是一个可执行目录。
; 不需要管理员权限：装到当前用户的程序目录，避免学生电脑上的 UAC 拦截。

#define MyAppName "数据工坊"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "数据工坊"
#define MyAppExeName "数据工坊.exe"
#define MyAppIcon "app.ico"

[Setup]
AppId={{8C6F2A31-4B7E-4D9A-9F52-3E7B1C6D8A40}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
; 默认装到当前用户程序目录（免管理员权限）；安装向导里可以任意改路径
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
; 不需要管理员权限，装到用户目录
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DisableProgramGroupPage=yes
; 强制显示「选择目标位置」页，且记住上次装过的路径
DisableDirPage=no
UsePreviousAppDir=yes
DirExistsWarning=auto
AllowNoIcons=yes
; 以下路径均相对本脚本所在目录（build\），换机器/换盘符也能直接编译
OutputDir=release
OutputBaseFilename=数据工坊_安装包_v{#MyAppVersion}
Compression=lzma2/ultra
SolidCompression=yes
WizardStyle=modern
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; 安装包本身约 200MB，磁盘空间检查留足余量
ExtraDiskSpaceRequired=0
MinVersion=10.0

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标:"
Name: "quicklaunchicon"; Description: "创建快速启动栏图标"; GroupDescription: "附加图标:"; Flags: unchecked

[Files]
; selfcheck.txt 是打包后自检生成的临时文件，不能进安装包（含构建机绝对路径）
Source: "dist\{#MyAppName}\*"; DestDir: "{app}"; \
    Excludes: "selfcheck.txt"; \
    Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; \
    IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; \
    IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; \
    IconFilename: "{app}\{#MyAppExeName}"; Tasks: quicklaunchicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 {#MyAppName}"; \
    Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
function InitializeSetup(): Boolean;
begin
  Result := True;
end;

{ 判断用户挑的文件夹能不能真的写进去：能创建目录 + 能落一个临时文件 }
function DirIsWritable(const Dir: String): Boolean;
var
  TmpFile: String;
begin
  Result := False;
  if Trim(Dir) = '' then Exit;
  if not ForceDirectories(Dir) then Exit;
  TmpFile := AddBackslash(Dir) + '.dw_write_test.tmp';
  Result := SaveStringToFile(TmpFile, 'ok', False);
  if Result then DeleteFile(TmpFile);
end;

{ 在「选择目标位置」页点下一步时拦一道，选到没权限的地方当场说清楚 }
function NextButtonClick(CurPageID: Integer): Boolean;
var
  Dir: String;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and (not WizardSilent) then
  begin
    Dir := WizardDirValue;
    if not DirIsWritable(Dir) then
    begin
      MsgBox('这个文件夹没有写入权限，装进去会失败。' + #13#10 + #13#10 +
             '请换一个位置，例如：' + #13#10 +
             '    D:\数据工坊' + #13#10 +
             '    E:\软件\数据工坊' + #13#10 + #13#10 +
             '或者点「浏览」换一个你自己的文件夹（桌面、文档都行）。' + #13#10 +
             '提示：C:\Program Files 这类系统目录需要管理员权限，普通安装装不进去。',
             mbError, MB_OK);
      Result := False;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  // 静默安装（/VERYSILENT）时不弹窗，否则会卡住自动化安装
  if (CurStep = ssPostInstall) and (not WizardSilent) then
  begin
    MsgBox('安装完成，程序在：' + #13#10 +
           ExpandConstant('{app}') + #13#10 + #13#10 +
           '桌面和开始菜单都能找到「{#MyAppName}」。' + #13#10 + #13#10 +
           '首次启动要加载分析引擎，约需十几秒，' + #13#10 +
           '请耐心等待窗口出现，不要重复双击。',
           mbInformation, MB_OK);
  end;
end;
