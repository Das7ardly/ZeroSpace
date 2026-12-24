Unicode true
Target amd64-unicode
!define APP "ZeroSpace"
!ifndef VERSION
  !define VERSION "0.4.7"
!endif
!ifndef SRC
  !define SRC "dist\ZeroSpace"
!endif
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\ZeroSpace"
Name "${APP} ${VERSION}"
OutFile "ZeroSpace-Setup-${VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\ZeroSpace"
InstallDirRegKey HKCU "${UNKEY}" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64
BrandingText "ZeroSpace ${VERSION} - ASHKELAD toolkit"

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "ZeroSpace"
VIAddVersionKey "CompanyName" "ASHKELAD"
VIAddVersionKey "FileDescription" "ZeroSpace installer"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Copyright (c) 2026 Kikka / ASHKELAD"

!include "MUI2.nsh"
!define MUI_ICON "..\assets\zerospace.ico"
!define MUI_UNICON "..\assets\zerospace.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "welcome.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "welcome.bmp"
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_RIGHT
!define MUI_HEADERIMAGE_BITMAP "header.bmp"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "ZeroSpace shows what fills your disk and removes apps with everything they leave behind.$\r$\n$\r$\nIt installs for your account only, no admin needed. For uninstalling apps and restore points, ZeroSpace asks for admin rights when it needs them.$\r$\n$\r$\nClick Next to continue."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Start ZeroSpace"
!define MUI_FINISHPAGE_RUN_FUNCTION StartApp

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function StartApp
  ; ZeroSpace asks for administrator rights itself: start it through the shell so Windows shows UAC
  ExecShell "open" "$INSTDIR\ZeroSpace.exe"
FunctionEnd

Function .onInit
  nsExec::Exec 'taskkill /IM ZeroSpace.exe /F'
  Pop $0
FunctionEnd

Section "ZeroSpace (required)" SecMain
  SectionIn RO
  SetOutPath "$INSTDIR"
  ; a running ZeroSpace (it runs as administrator) can't be replaced: ask to close it
  retry:
  Delete "$INSTDIR\ZeroSpace.exe.old"
  ClearErrors
  IfFileExists "$INSTDIR\ZeroSpace.exe" 0 free
  Rename "$INSTDIR\ZeroSpace.exe" "$INSTDIR\ZeroSpace.exe.old"
  IfErrors 0 free
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "ZeroSpace is running. Close it, then click Retry." /SD IDCANCEL IDRETRY retry IDCANCEL cancel
  free:
  Delete "$INSTDIR\ZeroSpace.exe.old"
  RMDir /r "$INSTDIR\_internal"
  File /r "${SRC}\*.*"
  Goto copied
  cancel:
  Abort "ZeroSpace is still running."
  copied:
  WriteUninstaller "$INSTDIR\Uninstall ZeroSpace.exe"
  CreateDirectory "$SMPROGRAMS\ZeroSpace"
  CreateShortcut "$SMPROGRAMS\ZeroSpace\ZeroSpace.lnk" "$INSTDIR\ZeroSpace.exe" "" "$INSTDIR\ZeroSpace.exe" 0
  CreateShortcut "$SMPROGRAMS\ZeroSpace\Uninstall ZeroSpace.lnk" "$INSTDIR\Uninstall ZeroSpace.exe"
  WriteRegStr HKCU "${UNKEY}" "DisplayName" "ZeroSpace"
  WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNKEY}" "Publisher" "ASHKELAD"
  WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\ZeroSpace.exe"
  WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\Uninstall ZeroSpace.exe"'
  WriteRegStr HKCU "${UNKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall ZeroSpace.exe" /S'
  WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
SectionEnd

Section "Desktop shortcut" SecDesk
  CreateShortcut "$DESKTOP\ZeroSpace.lnk" "$INSTDIR\ZeroSpace.exe" "" "$INSTDIR\ZeroSpace.exe" 0
SectionEnd

Section "Uninstall"
  nsExec::Exec 'taskkill /IM ZeroSpace.exe /F'
  Pop $0
  un_retry:
  ClearErrors
  Delete "$INSTDIR\ZeroSpace.exe"
  IfErrors 0 +3
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "ZeroSpace is running. Close it, then click Retry." /SD IDCANCEL IDRETRY un_retry
  Abort "ZeroSpace is still running."
  Delete "$DESKTOP\ZeroSpace.lnk"
  RMDir /r "$SMPROGRAMS\ZeroSpace"
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\Uninstall ZeroSpace.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNKEY}"
  IfSilent done
  IfFileExists "$LOCALAPPDATA\ZeroSpace\*.*" 0 done
  MessageBox MB_YESNO|MB_ICONQUESTION "Also delete ZeroSpace's settings, history and quarantine?$\r$\n$\r$\nItems in quarantine can no longer be put back after this." /SD IDNO IDNO done
  RMDir /r "$LOCALAPPDATA\ZeroSpace"
  done:
SectionEnd
