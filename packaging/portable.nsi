Unicode true
Target amd64-unicode
!ifndef VERSION
  !define VERSION "0.4.7"
!endif
!ifndef SRC
  !define SRC "dist\ZeroSpace"
!endif
Name "ZeroSpace Portable ${VERSION}"
OutFile "ZeroSpace-Portable-${VERSION}.exe"
InstallDir "$DESKTOP\ZeroSpace Portable"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64
Icon "..\assets\zerospace.ico"
BrandingText "ZeroSpace Portable ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "ZeroSpace Portable"
VIAddVersionKey "CompanyName" "ASHKELAD"
VIAddVersionKey "FileDescription" "ZeroSpace portable (unpacks to a folder)"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Copyright (c) 2026 Kikka / ASHKELAD"
DirText "ZeroSpace Portable unpacks to this folder. Nothing is installed and nothing is written to the registry. Run ZeroSpace.exe from there."
Page directory
Page instfiles
Section
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\_internal"
  File /r "${SRC}\*.*"
  IfSilent +2
  ExecShell "open" "$INSTDIR\ZeroSpace.exe"
SectionEnd
