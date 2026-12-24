"""Fast scan of a whole NTFS drive: native/zs-mft reads the drive's file table in one
go instead of opening every folder. Qt-free, read-only.

It needs administrator rights and a whole local NTFS drive. In every other case, and
when anything goes wrong, scan() returns None and the caller walks the folders instead.
"""
import array
import os
import struct
import subprocess
import sys
import threading
import time

from . import fmt
from .paths import IS_WIN, demo_mode, resource_path
from .scanner import BIG_FILE, TOP_FILES, Node, ScanResult, add_hidden

NO_WINDOW = 0x08000000
CATS = list(fmt.CATEGORIES)
KINDS = ("dir", "file", "group")


class Stopped(Exception):
    pass


def helper_path():
    """The helper next to the program, or the one built from source, or ''."""
    exe = "zs-mft.exe" if IS_WIN else "zs-mft"
    for p in (resource_path(exe), resource_path(os.path.join("native", "target", "release", exe))):
        if p.is_file():
            return str(p)
    return ""


def is_ntfs(drive):
    import ctypes
    name = ctypes.create_unicode_buffer(32)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(drive, None, 0, None, None, None, name, len(name))
    return bool(ok) and name.value == "NTFS"


def device_for(path):
    """'C:\\\\' -> '\\\\\\\\.\\\\C:' when the fast scan can be used there, else ''."""
    if not IS_WIN or demo_mode() or not helper_path():
        return ""
    drive = os.path.splitdrive(path)[0]
    if len(drive) != 2 or path.rstrip("\\/") != drive:
        return ""                       # one folder: walking it is quick enough
    from . import winapps
    from .drives import FIXED, REMOVABLE
    import ctypes
    if ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") not in (FIXED, REMOVABLE):
        return ""
    return rf"\\.\{drive}" if winapps.is_admin() and is_ntfs(drive + "\\") else ""


def _options(big_file, exact):
    lines = [f"{big_file} {TOP_FILES} {'once' if exact else 'all'}", f"O {CATS.index('other')} -"]
    lines += [f"E {CATS.index(cat)} {ext}" for ext, cat in fmt.EXT.items()]
    lines += [f"N {CATS.index('system')} {name}" for name in fmt.SYSTEM_FILES]
    return "\n".join(lines).encode()


def _run(device, options, progress, cancel):
    """The helper's raw result. Raises Stopped, or OSError with its message."""
    p = subprocess.Popen([helper_path(), device], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=NO_WINDOW if IS_WIN else 0)
    state = {"stopped": False, "error": "", "done": False}

    def watch():                        # progress lines come about ten times a second
        for raw in p.stderr:
            word, _, rest = raw.decode("utf-8", "replace").strip().partition(" ")
            if word == "P" and progress:
                done, total = map(int, rest.split())
                progress(done, total)
            elif word == "ERROR":
                state["error"] = rest

    def stopper():
        while not state["done"]:
            if cancel and cancel():
                state["stopped"] = True
                p.kill()
                return
            time.sleep(0.05)

    threads = [threading.Thread(target=t, daemon=True) for t in (watch, stopper)]
    for t in threads:
        t.start()
    try:
        try:
            p.stdin.write(options)
            p.stdin.close()
        except OSError:
            pass                        # it ended early: the exit code tells
        data = p.stdout.read()
        code = p.wait()
    finally:
        state["done"] = True
    threads[0].join(2)
    if state["stopped"]:
        raise Stopped
    if code:
        raise OSError(state["error"] or f"zs-mft ended with {code}")
    return data


class _Reader:
    def __init__(self, data):
        self.data = memoryview(data)
        self.at = 0

    def take(self, n):
        part = self.data[self.at:self.at + n]
        if len(part) != n:
            raise ValueError("the result is cut off")
        self.at += n
        return part

    def column(self, code, count):
        a = array.array(code)
        a.frombytes(self.take(count * a.itemsize))
        if sys.byteorder != "little":
            a.byteswap()
        return a

    def names(self, size, count):
        out = bytes(self.take(size)).decode("utf-16-le", "surrogatepass").split("\0")
        if len(out) != count + 1:
            raise ValueError("the names don't match the rows")
        return out


def parse(data, root_path):
    """Helper result -> (root Node, top files, file count, hard link bytes, damaged records).
    The layout is described in native/src/tree.rs, write_result."""
    r = _Reader(data)
    if bytes(r.take(4)) != b"ZSM1":
        raise ValueError("not a scan result")
    n, ncats, name_bytes, ntop, top_bytes, damaged = struct.unpack("<6I", r.take(24))
    files, linked = struct.unpack("<2Q", r.take(16))
    kind = r.take(n)
    parent = r.column("I", n)
    size, alloc = r.column("Q", n), r.column("Q", n)
    nfiles, ndirs = r.column("I", n), r.column("I", n)
    mtime = r.column("d", n)
    cat_count = r.take(n)
    cat_id, cat_size = r.take(ncats), r.column("Q", ncats)
    names = r.names(name_bytes, n)
    nodes = []
    at = 0
    for i in range(n):
        k = kind[i]
        up = nodes[parent[i]] if i else None
        name = names[i] if i else root_path
        if k == 2:
            name = f"[{nfiles[i]} files]" if nfiles[i] > 1 else "[1 file]"
        node = Node(name, up, KINDS[k])
        node.size, node.alloc, node.files, node.dirs, node.mtime = size[i], alloc[i], nfiles[i], ndirs[i], mtime[i]
        end = at + cat_count[i]
        node.cats = {CATS[cat_id[j]]: cat_size[j] for j in range(at, end)} if k == 0 else CATS[cat_id[at]]
        at = end
        if up is not None:
            node.row = len(up.children)
            up.children.append(node)
        nodes.append(node)
    folder, tsize, tmtime = r.column("I", ntop), r.column("Q", ntop), r.column("d", ntop)
    tnames = r.names(top_bytes, ntop)
    top = [(tsize[i], os.path.join(nodes[folder[i]].path(), tnames[i]), tmtime[i]) for i in range(ntop)]
    return nodes[0], top, files, linked, damaged


def scan_device(device, root_path, progress=None, cancel=None, big_file=BIG_FILE, exact=True):
    """Scan a drive (or a disk image in the tests). Raises Stopped, OSError or ValueError."""
    t0 = time.monotonic()
    data = _run(device, _options(big_file, exact), progress, cancel)
    root, top, _, linked, damaged = parse(data, root_path)
    return ScanResult(root, top, time.monotonic() - t0, False, damaged, exact, linked, method="table")


def scan(path, progress=None, cancel=None, exact=True):
    """ScanResult of a whole drive, or None when the folders must be walked instead.
    progress(done, total) counts file table records."""
    device = device_for(path)
    if not device:
        return None
    t0 = time.monotonic()
    try:
        res = scan_device(device, path, progress, cancel, exact=exact)
    except Stopped:
        return ScanResult(Node(path, None), [], time.monotonic() - t0, True, 0, exact, method="table")
    except (OSError, ValueError, struct.error, IndexError):
        return None
    add_hidden(res, path)
    return res
