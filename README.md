# ZeroSpace

Shows what fills your disk, cleans what is safe to clean, and removes apps together with what they leave behind. For Windows 10 and 11, 64-bit. Part of the ASHKELAD toolkit.

**[Download the latest version](https://github.com/Das7ardly/ZeroSpace/releases/latest)**

![Home page](docs/home.png)

## Install

- **ZeroSpace-Setup-x.y.z.exe** installs for your Windows account, with a Start menu entry and an optional desktop icon. Remove it from Settings > Apps.
- **ZeroSpace-Portable-x.y.z.exe** unpacks ZeroSpace into a folder you choose. Run `ZeroSpace.exe` from there; delete the folder to remove it.

No Python needed. The files aren't code-signed, so Windows may show "Windows protected your PC": click **More info**, then **Run anyway**. `SHA256SUMS.txt` in each release has the checksums.

ZeroSpace asks for administrator rights when it starts. Windows needs them for last-used times, restore points and leftovers in Program Files.

## What it does

- **Home**: how much can go now, a Clean button, a map of the last scan and your drives.
- **Clean up**: Recycle Bin, temp files, crash dumps, browser caches and old installers in Downloads, measured before you clean. Windows' own files are left to Windows' Disk Cleanup.
- **Disk space**: scan a drive or folder and see it as bubbles or tiles, coloured by file type or age, with the app each folder belongs to. "Exact sizes" counts hard links once and measures real size on disk. Whole NTFS drives are read from their file table, which takes seconds.
- **What grew**: every scan is compared with an earlier one, so you see which folders and files took the space since.
- **Find files**: your largest files, and duplicates compared by content. At least one copy always stays.
- **Uninstall apps**: size on disk, last used and startup entries for every app, Store apps included. Runs the app's own uninstaller, silently when it can, then lists what stayed behind. Finds Steam games and other entries whose files are already gone.
- **Leftovers**: folders, startup entries, scheduled tasks and registry keys of apps you removed earlier.
- **Restore points**: list, create, delete and restore.
- **History & undo**: everything ZeroSpace removed, and a way to put back what is in quarantine.

![Disk space](docs/disk-space.png)
![Uninstall apps](docs/apps.png)

## Safety

- For files you choose each time: quarantine (put back within 30 days) or delete for good. Registry items, services and tasks are always backed up first.
- Every removal passes `zerospace/winsafe.py`, which refuses Windows folders, Windows' part of the registry, Windows services and tasks, other accounts' profiles and folders of installed apps, whatever a scan says.
- More than 120 registry items for one app is treated as a scan mistake, and none of them are removed.

Settings, history and the quarantine are in `%LOCALAPPDATA%\ZeroSpace`. ZeroSpace has no telemetry and makes no network connections of its own. To show what grew it keeps the names and sizes of larger folders from past scans in the same place.

## Run from source

Python 3.10 or newer: `run_zerospace.bat`. For a fake drive and fake apps, where everything is safe to click: `run_zerospace_demo.bat`.

The fast scan is a small Rust program without dependencies in `native/`: `cargo build --release` there turns it on. Without it, without administrator rights or on other file systems, ZeroSpace walks the folders.

Tests: `tools/run_tests.sh` (Git Bash on Windows, or Linux; needs `pip install pyflakes`). They use fake data only.

## Build

On Windows with Python 3.12, PyInstaller, Rust and [NSIS](https://nsis.sourceforge.io): `tools\build_windows.ps1`. It writes both exe files to `release\` and checks that they install, start and uninstall. GitHub Actions runs the same script on every push, and a tag such as `v1.0.0` publishes a release with the notes from `CHANGELOG.md`. `tools/build_windows_on_linux.sh` builds with Wine.
