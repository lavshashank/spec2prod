; Inno Setup script. Installs for the current user, so no administrator password is needed.
[Setup]
AppName=Spec2Prod
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\Spec2Prod
DefaultGroupName=Spec2Prod
PrivilegesRequired=lowest
SourceDir=..
OutputDir=dist
OutputBaseFilename=Spec2Prod-Setup
SetupIconFile=icon.ico
[Files]
Source: "dist\Spec2Prod\*"; DestDir: "{app}"; Flags: recursesubdirs
[Icons]
Name: "{group}\Spec2Prod"; Filename: "{app}\Spec2Prod.exe"
[Run]
Filename: "{app}\Spec2Prod.exe"; Description: "Open Spec2Prod"; Flags: postinstall nowait
