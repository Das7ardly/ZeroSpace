Unicode true
!ifdef AMD64            ; only for testing with 64-bit-only Wine; the Windows NSIS has no such stub
  Target amd64-unicode
!endif
!define APP "ZeroSpace"
!ifndef VERSION
  !define VERSION "0.0.0"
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
!define MUI_WELCOMEPAGE_TEXT "ZeroSpace shows what fills your disk and removes apps with everything they leave behind.$\r$\n$\r$\nThe installer itself needs no admin rights and installs for your account only. ZeroSpace asks for them each time it starts: Windows needs that to list last-used times, make restore points and remove leftovers.$\r$\n$\r$\nClick Next to continue."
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

; Windows locks a running exe against writing: opening it for append tells whether it
; runs. It is never killed, because it could be in the middle of moving files.
!macro WaitUntilClosed UN
Function ${UN}WaitUntilClosed
  retry:
  IfFileExists "$INSTDIR\ZeroSpace.exe" 0 done
  ClearErrors
  FileOpen $0 "$INSTDIR\ZeroSpace.exe" a
  IfErrors busy
  FileClose $0
  Goto done
  busy:
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "ZeroSpace is running. Close it, then click Retry." /SD IDCANCEL IDRETRY retry
  Abort "ZeroSpace is still running."
  done:
FunctionEnd
!macroend
!insertmacro WaitUntilClosed ""
!insertmacro WaitUntilClosed "un."

Section "ZeroSpace (required)" SecMain
  SectionIn RO
  SetOutPath "$INSTDIR"
  Call WaitUntilClosed
  RMDir /r "$INSTDIR\_internal"
  File /r "${SRC}\*.*"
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
  Call un.WaitUntilClosed
  Delete "$INSTDIR\ZeroSpace.exe"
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
