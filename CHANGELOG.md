# Changelog

## 1.1.0 (24.12.2026)

**New**
- Fast scan: whole NTFS drives are read from the drive's own file table (like WizTree does) instead of opening every folder. On a test drive with 1.24 million files it took 5 seconds instead of 8 minutes. ZeroSpace falls back to the normal scan for single folders, other file systems and network drives.
- What grew: next to Bubbles and Tiles on Disk space. Compares a scan with an earlier one and shows which folders and files grew or shrank by 100 MB or more. Home shows the total and the biggest grower.

**Changed**
- With "Exact sizes", files that Windows keeps under two names are counted in their usual folder (System32) and not in WinSxS. The fast scan counts every file with several names once, also outside Windows, so totals match what Windows reports as used.
- Stopping a fast scan keeps the previous result on screen.

## 1.0.0 (24.12.2026)

First public release.

**Fixed**
- Duplicates: files of 64 to 128 KB that differ only after the first 64 KB were reported as identical. They are now compared completely. Before copies are removed, ZeroSpace also checks that the one that stays is still there and unchanged.
- Crash when closing the app, caused by a drawing error in the bubble map ("+N more") and by closing while it was still measuring. The same error left part of the map undrawn.
- "Deleted" could be shown for linked folders that were still there. The freed space now counts only what was really deleted, also when files in use were kept.
- Security: app names from the registry were placed in a PowerShell command unescaped when making a restore point. Windows' own tools are now started by full path.
- Disconnected network drives no longer hold up the start. They are listed, but only read when you scan them.
- "Ready to clean" is one figure everywhere: what is ticked on Clean up. Your ticks stay after "Measure again".
- History said items deleted for good could be undone.
- A damaged history file is kept instead of being overwritten, and long removals are saved to History as they go.
- Deleting a folder while a new scan was running could damage the tree.
- The restore point setting no longer turns itself on when ZeroSpace runs without administrator rights.
- The installer checks whether ZeroSpace is running and asks you to close it, instead of ending it.

**Faster**
- Home used about 20% of a processor core while open because of its animation; it now uses about 2%.
- Undo, emptying the quarantine and measuring its size no longer freeze the window.

**Code**
- Tests and the Windows build run on GitHub for every change.

## 0.4.7
- Home page, bubble map, drives in the sidebar.

## 0.4.6
- Finds list entries of apps and Steam games that are already gone.

## 0.4.5
- Deeper registry search for leftovers.

## 0.4.0
- Find files (large files and duplicates), exact sizes, Store apps, silent uninstall, delete for good.

## 0.3.1
- `winsafe.py`, the last check before anything is removed.
