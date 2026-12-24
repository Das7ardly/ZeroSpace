"""Drives on this PC. Qt-free.

Network drives are listed by letter only: asking a disconnected one for its size
blocks for about 21 seconds, once per letter, before the window can open.
"""
import os
import shutil
import string
from dataclasses import dataclass

from .paths import IS_WIN, demo_mode

REMOVABLE, FIXED, NETWORK, RAMDISK = 2, 3, 4, 6       # GetDriveTypeW


@dataclass
class Drive:
    name: str               # "C:"
    path: str               # "C:\\"
    used: int = 0
    total: int = 0
    network: bool = False

    @property
    def free(self):
        return max(self.total - self.used, 0)

    @property
    def used_share(self):
        return self.used / self.total if self.total else 0.0


def windows_drives(mask=None, kind=None, usage=shutil.disk_usage):
    """All drives with a letter. The arguments are replaced by tests."""
    if mask is None:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        kind = ctypes.windll.kernel32.GetDriveTypeW
    out = []
    for i, letter in enumerate(string.ascii_uppercase):
        if not mask >> i & 1:
            continue
        path = f"{letter}:\\"
        k = kind(path)
        if k == NETWORK:
            out.append(Drive(f"{letter}:", path, network=True))
        elif k in (REMOVABLE, FIXED, RAMDISK):
            try:
                total, used, _ = usage(path)
            except OSError:
                continue                # card reader without a card, locked BitLocker drive
            out.append(Drive(f"{letter}:", path, used, total))
    return out


def list_drives(network=False):
    """Local drives, plus the network ones when asked."""
    out = []
    if demo_mode():
        from . import demo
        out.append(Drive("Demo drive (X:)", demo.build(), int(289e9), int(476e9)))
    if IS_WIN:
        out += [d for d in windows_drives() if network or not d.network]
    elif not demo_mode():
        u = shutil.disk_usage(os.sep)
        out.append(Drive(os.sep, os.sep, u.used, u.total))
    return out
