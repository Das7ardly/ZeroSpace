# Build ZeroSpace on Windows: exe, installer and portable exe into release\.
# Needs Python 3.12 with requirements.txt and pyinstaller, Rust (cargo) and NSIS (makensis).
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed ($LASTEXITCODE)" } }

$version = python -c "import zerospace; print(zerospace.VERSION)"; Check "version"
if (-not (Select-String -Path packaging\version_info.txt -SimpleMatch "'$version'" -Quiet)) {
    throw "packaging\version_info.txt is not at $version"
}
cargo build --release --locked --manifest-path native\Cargo.toml; Check "fast scan helper"
python -m PyInstaller --noconfirm --clean packaging\zerospace.spec; Check "PyInstaller"
$dist = Resolve-Path dist\ZeroSpace
if (-not (Test-Path "$dist\_internal\zs-mft.exe")) { throw "the fast scan helper is not in the build" }

# the built exe must open every page and end by itself
$smoke = Join-Path (Get-Location) "build\smoke"
New-Item -ItemType Directory -Force $smoke | Out-Null
$env:ZEROSPACE_DEMO = "1"; $env:ZEROSPACE_SMOKE = $smoke; $env:ZEROSPACE_DATA_DIR = Join-Path $env:TEMP "zs-smoke"
$p = Start-Process "$dist\ZeroSpace.exe" -PassThru
if (-not $p.WaitForExit(180000)) { $p.Kill(); throw "the built exe did not finish its smoke test" }
if ($p.ExitCode -ne 0) { throw "the built exe ended with $($p.ExitCode)" }
if (-not (Select-String -Path "$smoke\smoke.txt" -Pattern "pages ok" -Quiet)) { throw "smoke test failed" }
Remove-Item Env:ZEROSPACE_SMOKE, Env:ZEROSPACE_DEMO, Env:ZEROSPACE_DATA_DIR

$makensis = (Get-Command makensis -ErrorAction SilentlyContinue).Source
if (-not $makensis) { $makensis = "${env:ProgramFiles(x86)}\NSIS\makensis.exe" }
if (-not (Test-Path $makensis)) { choco install nsis -y --no-progress; Check "NSIS install" }
New-Item -ItemType Directory -Force release | Out-Null
Push-Location packaging
foreach ($kind in "installer", "portable") {
    & $makensis /V2 "/DVERSION=$version" "/DSRC=$dist" "$kind.nsi"; Check $kind
}
Move-Item -Force "ZeroSpace-*-$version.exe" ..\release\
Pop-Location

# install and remove once, silently, in a folder of its own
$dir = Join-Path $env:TEMP "zs-install"
Start-Process "release\ZeroSpace-Setup-$version.exe" -ArgumentList "/S", "/D=$dir" -Wait
if (-not (Test-Path "$dir\ZeroSpace.exe")) { throw "the installer did not install" }
$key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ZeroSpace"
if ((Get-ItemProperty $key).DisplayVersion -ne $version) { throw "wrong version in Installed apps" }
Start-Process "$dir\Uninstall ZeroSpace.exe" -ArgumentList "/S", "_?=$dir" -Wait
if ((Test-Path "$dir\ZeroSpace.exe") -or (Test-Path $key)) { throw "the uninstaller left things behind" }
$dir = Join-Path $env:TEMP "zs-portable"
Start-Process "release\ZeroSpace-Portable-$version.exe" -ArgumentList "/S", "/D=$dir" -Wait
if (-not (Test-Path "$dir\ZeroSpace.exe")) { throw "the portable exe did not unpack" }
Get-ChildItem release | Format-Table Name, Length
