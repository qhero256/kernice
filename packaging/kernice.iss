; Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
; SPDX-License-Identifier: GPL-3.0-or-later
; The installer of Windows (Inno Setup 6.3 or newer). build.py fills what is between @@ and compiles it.
#define From "@@FROM@@"

[Setup]
AppId=net.qhero.kernice
AppName=Kernice
AppVersion=@@V@@
AppVerName=Kernice @@V@@
AppPublisher=Qhero
AppPublisherURL=https://qhero.net
AppSupportURL=@@SITE@@
AppUpdatesURL=@@SITE@@/releases
AppCopyright=© 2026 Qhero · GPL-3.0-or-later
VersionInfoVersion=@@V@@
VersionInfoDescription=Kernice
VersionInfoCopyright=© 2026 Qhero · GPL-3.0-or-later
MinVersion=10.0
; Always the same folder: the part that works with permission only trusts what is in Program Files
DefaultDirName={autopf}\Kernice
UsePreviousAppDir=no
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
ShowLanguageDialog=no
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible or arm64
CloseApplications=force
RestartApplications=no
ChangesEnvironment=yes
WizardStyle=modern
SetupIconFile={#From}\program\ui\kernice.ico
UninstallDisplayIcon={app}\ui\kernice.ico
UninstallDisplayName=Kernice
Compression=lzma2/max
SolidCompression=yes
OutputDir=@@OUT@@
OutputBaseFilename=Kernice-@@V@@-setup

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
#define Lang(str Code, str File) FileExists(CompilerPath + "Languages\" + File + ".isl") ? "Name: """ + Code + """; MessagesFile: ""compiler:Languages\" + File + ".isl""" : "; " + File + " does not come with this Inno Setup"
#emit Lang("es", "Spanish")
#emit Lang("pt", "BrazilianPortuguese")
#emit Lang("fr", "French")
#emit Lang("it", "Italian")
#emit Lang("de", "German")
#emit Lang("ru", "Russian")
#emit Lang("ar", "Arabic")
#emit Lang("ja", "Japanese")
#emit Lang("ko", "Korean")

[Tasks]
Name: desktop; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
; An update: nothing of the one before stays
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\ui"
Type: filesandordirs; Name: "{app}\python"

[Files]
Source: "{#From}\program\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "{#From}\bin\*"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "{#From}\python-amd64\*"; DestDir: "{app}\python"; Flags: recursesubdirs ignoreversion; Check: IsX64OS
Source: "{#From}\python-arm64\*"; DestDir: "{app}\python"; Flags: recursesubdirs ignoreversion; Check: IsArm64
Source: "{#From}\python-win32\*"; DestDir: "{app}\python"; Flags: recursesubdirs ignoreversion; Check: IsX86OS

[Icons]
Name: "{commonprograms}\Kernice"; Filename: "{app}\python\pythonw.exe"; Parameters: "-I -B ""{app}\app\kernice.py"" open"; WorkingDir: "{app}"; IconFilename: "{app}\ui\kernice.ico"; AppUserModelID: "Qhero.Kernice"
Name: "{commondesktop}\Kernice"; Filename: "{app}\python\pythonw.exe"; Parameters: "-I -B ""{app}\app\kernice.py"" open"; WorkingDir: "{app}"; IconFilename: "{app}\ui\kernice.ico"; AppUserModelID: "Qhero.Kernice"; Tasks: desktop
; The icon next to the clock, to start it now as the person and not as an administrator (see [Run])
Name: "{app}\bin\icon"; Filename: "{app}\python\pythonw.exe"; Parameters: "@@ARGS@@"; WorkingDir: "{app}"

[Registry]
Root: HKLM; Subkey: "SOFTWARE\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Kernice"; ValueData: "@@RUN@@"; Flags: uninsdeletevalue
Root: HKLM; Subkey: "SOFTWARE\Classes\AppUserModelId\Qhero.Kernice"; ValueType: string; ValueName: "DisplayName"; ValueData: "Kernice"; Flags: uninsdeletekey
Root: HKLM; Subkey: "SOFTWARE\Classes\AppUserModelId\Qhero.Kernice"; ValueType: string; ValueName: "IconUri"; ValueData: "{app}\ui\kernice.png"

[Run]
; Python writes nothing here by itself: what is compiled is made once now (half the memory at every start) and leaves with the rest
Filename: "{app}\python\python.exe"; Parameters: "-I -m compileall -q ""{app}\app"""; Flags: runhidden
; Explorer opens it, so it never runs as an administrator, not even if the installer was started from a console that was
Filename: "{win}\explorer.exe"; Parameters: """{app}\bin\icon.lnk"""; Flags: runasoriginaluser nowait
Filename: "{win}\explorer.exe"; Parameters: """{commonprograms}\Kernice.lnk"""; Description: "{cm:LaunchProgram,Kernice}"; Flags: postinstall runasoriginaluser nowait skipifsilent

[UninstallRun]
Filename: "{app}\python\python.exe"; Parameters: "-I -B ""{app}\app\kernice.py"" farewell"; Flags: runhidden; RunOnceId: "farewell"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\state"
Type: dirifempty; Name: "{app}"

[Code]
const
  Env = 'SYSTEM\CurrentControlSet\Control\Session Manager\Environment';

function Twice(P: String): String;
begin
  Result := P;
  StringChangeEx(Result, '\', '\\', True);
end;

{ The word «kernice» for the console. If the list of folders of Windows cannot be read, it is left alone. }
procedure Folders(Add: Boolean);
var
  Old, Now, Mine: String;
begin
  Mine := ExpandConstant('{app}\bin');
  if not RegQueryStringValue(HKLM, Env, 'Path', Old) or (Old = '') then
    exit;
  Now := ';' + Old + ';';
  if Add then begin
    if Pos(';' + Uppercase(Mine) + ';', Uppercase(Now)) > 0 then
      exit;
    if Old[Length(Old)] = ';' then
      Now := Old + Mine + ';'      { so that taking it away leaves the list letter by letter as it was }
    else
      Now := Old + ';' + Mine;
  end else begin
    if Pos(';' + Uppercase(Mine) + ';', Uppercase(Now)) = 0 then
      exit;
    Delete(Now, Pos(';' + Uppercase(Mine) + ';', Uppercase(Now)), Length(Mine) + 1);
    Now := Copy(Now, 2, Length(Now) - 2);
  end;
  RegWriteExpandStringValue(HKLM, Env, 'Path', Now);
end;

{ «kernice uninstall --keep» leaves the improvements, and with them the notes that can undo them: they wait here in case Kernice comes back. }
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssInstall) and DirExists(ExpandConstant('{app}\kept')) and not DirExists(ExpandConstant('{app}\state')) then begin
    RenameFile(ExpandConstant('{app}\kept'), ExpandConstant('{app}\state'));
    DeleteFile(ExpandConstant('{app}\state\keep'));
  end;
  if CurStep = ssPostInstall then
    Folders(True);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then begin
    Folders(False);
    if FileExists(ExpandConstant('{app}\state\keep')) then
      RenameFile(ExpandConstant('{app}\state'), ExpandConstant('{app}\kept'));
  end;
  if CurUninstallStep = usPostUninstall then begin
    Sleep(2000);    { Windows writes these a moment after the shortcut goes }
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Search\JumplistData', 'Qhero.Kernice');
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\RunNotification', 'StartupTNotiKernice');
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\RunNotification', 'Kernice');
  end;
end;
