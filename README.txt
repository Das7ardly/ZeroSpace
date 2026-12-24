ZeroSpace 0.4.0  (ASHKELAD toolkit)
Disk space map + uninstaller with leftover finder.

RUN
  run_zerospace.bat        your real PC (installs PySide6 the first time)
  run_zerospace_demo.bat   fake drive and fake apps, safe to click everything
  Needs Python 3.10+ for Windows. Windows 10/11.

WHAT WORKS IN THE PREVIEW
  Overview      drives, quick wins measured on your PC (Recycle Bin, temp, Windows Update
                downloads, old installers, crash dumps, browser caches, hiberfil.sys)
  Disk space    scan any drive or folder, tree + treemap, colour by type or age,
                "Belongs to" app column, largest 500 files, right-click menu
  Uninstall     all installed apps with size measured on disk, last used (admin),
                startup entries, filters, batch selection
                Uninstall runs the app's OWN uninstaller (same as Windows Settings),
                optional restore point (admin), then lists leftovers as Safe/Likely/Review
                "Show leftovers first" lists what would stay behind, changes nothing

NEW IN 0.4.7
  Home                 new first page: "Ready to free" with one Clean button (runs the Clean up
                     page's own clean, same confirmation and safety gates), a small bubble map of
                     the last scan, and cards for Clean up, Disk space, Apps and Big files.
  Bubble map           Disk space shows folders as bubbles (bigger bubble, more space) or as
                     tiles, your choice. Folders holding measured quick wins get a badge with the
                     space you can free there.
  Sidebar drives       every drive with a usage bar and what can be freed now.
  Clean up             the Overview page is now called Clean up.
  Demo fix             the demo drive really took ~290 GB of disk (truncate() fills with zeros on
                     Windows). Now it is truly sparse: 6 MB. Delete %LOCALAPPDATA%\ZeroSpace\demo-drive
                     if an older demo left one behind.

NEW IN 0.4.0
  Remove: you choose   "Move to quarantine" (undo for 30 days) or "Delete for good" (space is
                     freed now). Registry items are always backed up first either way.
  Restore point        made automatically before registry, service or task removal (admin).
  Find files           new page. Large files and duplicates (size, then start/middle/end
                     sample, then full BLAKE2 hash; hard links and OneDrive online-only files
                     skipped). Windows, Program Files, ProgramData and AppData are never
                     scanned; at least one copy of every file always stays.
  Exact sizes          disk map option, like WizTree: hard-linked Windows files (WinSxS)
                     counted once, real size on disk (cluster size, NTFS/CompactOS
                     compression), whole-drive scans show the part Windows hides
                     (NTFS metadata, shadow copies, no-access folders) as one item.
  Store apps           Microsoft Store apps listed and removable (system packages refused).
  Silent uninstall     like Bulk Crap Uninstaller: Inno Setup, NSIS and MSI uninstallers run
                     silently even when the app doesn't say how.
  Safety (winsafe)     new gates: Windows startup entries, folders holding an installed app,
                     finder files inside Program Files/ProgramData/Windows, system Store
                     packages; Program Files folders with programs in them (portable apps)
                     are never pre-ticked as leftovers.

NEW IN 0.3.1
  winsafe.py           the last gate before anything is removed (see tests\test_winsafe.py).

NEW IN 0.3.0
  Deep registry search  after every uninstall (on by default, up to 2 min): services and
                     drivers, event log sources, COM components, App Paths, file types,
                     MSI records, network tracing keys, firewall rules, MuiCache,
                     compatibility records, SharedDLLs, notification settings, plus a full
                     walk of HKCU\Software and HKLM\SOFTWARE for keys named after the app
                     and values pointing into its folder. Single values can be removed and
                     put back, services are removed with sc delete after a .reg backup.
  Publisher matching  "Kingston Technology Company, Inc." now matches the Kingston folder/key
                     (Technology, Group, Labs, Studios... are stripped like Inc. and Ltd.).
  Program files are listed before the uninstaller runs, so traces that only mention
                     the .exe name are still found after the files are gone.
  Leftovers tab      "Find its traces": type the name of an app you already removed.

NEW IN 0.2.0
  Remove leftovers   works after an uninstall, from "Show leftovers first" and from the
                     Leftovers tab. Everything goes to a quarantine first:
                     folders are moved, registry keys exported to .reg, startup entries and
                     scheduled tasks saved. Put back from History & undo for 30 days.
                     Never touched: Windows, drive roots, Program Files/AppData/ProgramData
                     roots, Documents/Desktop/Downloads, shared vendor folders (Microsoft...).
  Leftovers tab      scan any time for traces of apps that are already gone: empty folders,
                     Program Files/ProgramData folders no app owns, startup entries and
                     scheduled tasks pointing at missing files, broken Apps & features
                     entries, ownerless registry keys (Review, never pre-ticked).
  Restore points     list, create (with your own description), delete, restore (PC restarts),
                     allow more than one per day, turn on System Protection for C:.
  History & undo     every removal, put back or delete for good.

STILL OFF
  Delete in the disk map and "Clean selected" in Quick wins.

TIPS
  Use "Restart as administrator" on the Uninstall page: it unlocks "last used"
  times (Windows Prefetch), restore points and all-users leftovers.
  A full C: scan of ~1M files takes about 1-2 minutes in this build.

Tests: python -m tests.test_core
