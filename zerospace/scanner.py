"""Folder size scanner. Qt-free, read-only.

Builds a tree of folders. Files of BIG_FILE or more get their own node;
smaller files in a folder are grouped into one "[n files]" node so a whole
drive fits in memory. Junctions and symlinks are skipped (no double counting).
"""
import heapq
import os
import shutil
import stat
import time

from .fmt import category, MB
from .paths import IS_WIN

BIG_FILE = 25 * MB
TOP_FILES = 500
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class Node:
    __slots__ = ("name", "parent", "size", "files", "dirs", "mtime", "children",
                 "cats", "kind", "_path", "row", "alloc")

    def __init__(self, name, parent, kind="dir"):
        self.name = name
        self.parent = parent
        self.size = 0
        self.files = 0
        self.dirs = 0
        self.mtime = 0.0
        self.children = [] if kind == "dir" else None
        self.cats = {} if kind == "dir" else None
        self.kind = kind          # dir | file | group
        self._path = None
        self.row = 0
        self.alloc = 0

    @property
    def is_dir(self):
        return self.kind == "dir"

    def path(self) -> str:
        if self._path is None:
            if self.parent is None:
                self._path = self.name
            elif self.kind == "group":
                self._path = self.parent.path()
            else:
                self._path = os.path.join(self.parent.path(), self.name)
        return self._path

    def main_cat(self) -> str:
        if isinstance(self.cats, str):
            return self.cats
        if not self.cats:
            return "other"
        k, v = max(self.cats.items(), key=lambda kv: kv[1])
        return k if v > 0 else "other"

    def find(self, path: str):
        """Find the node for a path below this one (case-insensitive on Windows)."""
        norm = os.path.normcase
        target = norm(os.path.normpath(path))
        node = self
        if norm(os.path.normpath(node.path())) == target:
            return node
        while node and node.children:
            nxt = None
            for c in node.children:
                if c.kind == "group":
                    continue
                cp = norm(os.path.normpath(c.path()))
                if target == cp:
                    return c
                if c.is_dir and target.startswith(cp.rstrip("\\/") + os.sep):
                    nxt = c
                    break
            node = nxt
        return None


class ScanResult:
    def __init__(self, root, top_files, seconds, cancelled, errors, exact=False, hardlink_bytes=0, hidden=0,
                 method="walk"):
        self.root = root
        self.top_files = top_files      # list of (size, path, mtime) largest first
        self.seconds = seconds
        self.cancelled = cancelled
        self.errors = errors
        self.exact = exact                      # sizes on disk were measured
        self.hardlink_bytes = hardlink_bytes    # counted once instead of several times
        self.hidden = hidden                    # space Windows does not let a scan see
        self.method = method                    # walk: folder by folder | table: fastscan.py
        self.earlier = []                       # times of earlier scans to compare with (scanhistory.py)


def _is_link(entry) -> bool:
    try:
        if entry.is_symlink():
            return True
        j = getattr(entry, "is_junction", None)
        if j and j():
            return True
        st = entry.stat(follow_symlinks=False)
        return bool(getattr(st, "st_file_attributes", 0) & REPARSE)
    except OSError:
        return True


def cluster_size(path):
    if not IS_WIN:
        try:
            return os.statvfs(path).f_frsize or 4096
        except (OSError, AttributeError):
            return 4096
    import ctypes
    drive = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
    spc, bps, free, total = (ctypes.c_ulong() for _ in range(4))
    if ctypes.windll.kernel32.GetDiskFreeSpaceW(drive, ctypes.byref(spc), ctypes.byref(bps),
                                                ctypes.byref(free), ctypes.byref(total)):
        return spc.value * bps.value or 4096
    return 4096


COMPRESSED, SPARSE = 0x800, 0x200
MFT_RESIDENT = 700          # files this small live inside their MFT record: no clusters


def allocated(path, size, attrs, cluster):
    """Size on disk, like WizTree's 'Allocated' column."""
    if size < MFT_RESIDENT:
        return 0
    if IS_WIN and attrs & (COMPRESSED | SPARSE):
        import ctypes
        from ctypes import wintypes
        high = wintypes.DWORD()
        f = ctypes.windll.kernel32.GetCompressedFileSizeW
        f.restype = wintypes.DWORD
        low = f(str(path), ctypes.byref(high))
        if low != 0xFFFFFFFF or ctypes.GetLastError() == 0:
            size = (high.value << 32) + low
    return -(-size // cluster) * cluster


def add_hidden(res, root_path):
    """Whole drive scanned with exact sizes: what the scan could not see (NTFS metadata,
    shadow copies, System Volume Information, folders without access) becomes one item."""
    root = res.root
    is_drive = len(root_path.rstrip("\\/")) <= 2 or root_path == "/"
    if not res.exact or res.cancelled or not is_drive:
        return
    try:
        used = shutil.disk_usage(root_path).used
    except OSError:
        return
    hidden = used - root.alloc
    if hidden <= max(used * 0.002, 64 * 1024 ** 2):
        return
    h = Node("[System, metadata and no-access areas]", root, "group")
    h.size = h.alloc = hidden
    h.cats = "system"
    root.children.append(h)
    root.size += hidden
    root.alloc += hidden
    root.cats["system"] = root.cats.get("system", 0) + hidden
    root.children.sort(key=lambda c: c.size, reverse=True)
    for i, c in enumerate(root.children):
        c.row = i
    res.hidden = hidden


def scan(root_path, progress=None, cancel=None, big_file=BIG_FILE, exact=False):
    """Scan root_path. progress(files, dirs, bytes, current_path) is called
    about 10 times a second; cancel() returning True stops early.
    exact=True works like WizTree: hard-linked files (Windows\\WinSxS is full of
    them) are counted once, and size on disk is measured (cluster rounding,
    NTFS compression / CompactOS)."""
    t0 = time.monotonic()
    cluster = cluster_size(root_path) if exact else 4096
    sysroot = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
    links = set()
    hardlink_bytes = 0
    root = Node(os.path.normpath(root_path) if not root_path.endswith((":\\", ":/")) else root_path, None)
    stack = [(root, root_path)]
    order = []
    heap = []
    files_seen = dirs_seen = bytes_seen = 0
    errors = 0
    last = 0.0
    cancelled = False
    tick = 0

    while stack:
        node, path = stack.pop()
        order.append(node)
        dirs_seen += 1
        try:
            it = os.scandir(path)
        except OSError:
            errors += 1
            continue
        small_n = 0
        small_s = 0
        small_a = 0
        small_m = 0.0
        small_cats = {}
        in_windows = exact and IS_WIN and (os.path.normcase(path) + os.sep).startswith(sysroot + os.sep)
        with it:
            for e in it:
                tick += 1
                try:
                    if e.is_dir(follow_symlinks=False):
                        if _is_link(e):
                            continue
                        child = Node(e.name, node)
                        node.children.append(child)
                        stack.append((child, e.path))
                        continue
                    if e.is_symlink():
                        continue
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    errors += 1
                    continue
                sz = st.st_size
                mt = st.st_mtime
                al = sz
                if exact:
                    if in_windows:
                        try:
                            s2 = os.stat(e.path, follow_symlinks=False)
                            if s2.st_nlink > 1:
                                key = (s2.st_dev, s2.st_ino)
                                if key in links:
                                    hardlink_bytes += sz
                                    sz = 0        # same data as a file already counted
                                else:
                                    links.add(key)
                        except OSError:
                            pass
                    al = allocated(e.path, sz, getattr(st, "st_file_attributes", 0), cluster) if sz else 0
                node.alloc += al
                cat = category(e.name)
                node.size += sz
                node.files += 1
                node.cats[cat] = node.cats.get(cat, 0) + sz
                if mt > node.mtime:
                    node.mtime = mt
                files_seen += 1
                bytes_seen += sz
                if sz >= big_file:
                    f = Node(e.name, node, "file")
                    f.size, f.files, f.mtime, f.cats, f.alloc = sz, 1, mt, cat, al
                    node.children.append(f)
                else:
                    small_n += 1
                    small_s += sz
                    small_a += al
                    small_cats[cat] = small_cats.get(cat, 0) + sz
                    if mt > small_m:
                        small_m = mt
                if sz > 0 and (len(heap) < TOP_FILES or sz > heap[0][0]):
                    item = (sz, e.path, mt)
                    if len(heap) < TOP_FILES:
                        heapq.heappush(heap, item)
                    else:
                        heapq.heapreplace(heap, item)
                if tick & 255 == 0:
                    now = time.monotonic()
                    if now - last > 0.1:
                        last = now
                        if progress:
                            progress(files_seen, dirs_seen, bytes_seen, path)
                        if cancel and cancel():
                            cancelled = True
                            break
        if small_n and small_s:
            g = Node(f"[{small_n} files]" if small_n > 1 else "[1 file]", node, "group")
            g.size, g.files, g.mtime, g.alloc = small_s, small_n, small_m, small_a
            g.cats = max(small_cats.items(), key=lambda kv: kv[1])[0]
            node.children.append(g)
        if cancelled:
            break

    for n in reversed(order):
        p = n.parent
        if p is not None:
            p.size += n.size
            p.alloc += n.alloc
            p.files += n.files
            p.dirs += 1 + n.dirs
            if n.mtime > p.mtime:
                p.mtime = n.mtime
            pc = p.cats
            for k, v in n.cats.items():
                pc[k] = pc.get(k, 0) + v
        n.children.sort(key=lambda c: c.size, reverse=True)
        for i, c in enumerate(n.children):
            c.row = i

    if progress:
        progress(files_seen, dirs_seen, bytes_seen, "")
    top = sorted(heap, reverse=True)
    res = ScanResult(root, top, time.monotonic() - t0, cancelled, errors, exact, hardlink_bytes)
    add_hidden(res, root_path)
    return res
