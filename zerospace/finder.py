"""Large file and duplicate file finders. Qt-free, read-only.

Duplicates are found the safe way:
  1. same size
  2. not the same file twice (hard links share one file ID: skipped)
  3. same samples (start, middle and end; files up to 128 KB completely)
  4. same full content (BLAKE2 hash)
Cloud placeholders (OneDrive "online only" files) are skipped so scanning never
downloads them. Windows and Program Files are skipped by default; winsafe
refuses to delete anything there anyway.
"""
import hashlib
import heapq
import os
import stat
import time
from dataclasses import dataclass, field

from .fmt import category
from .paths import IS_WIN

REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
CLOUD_ATTRS = 0x1000 | 0x40000 | 0x400000      # OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS
SYSTEM_ATTR = 0x4
CHUNK = 64 * 1024


@dataclass
class FileInfo:
    path: str
    size: int
    mtime: float
    checked: bool = False

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def folder(self):
        return os.path.dirname(self.path)

    @property
    def cat(self):
        return category(self.name)


@dataclass
class DupGroup:
    size: int
    files: list = field(default_factory=list)

    @property
    def wasted(self):
        return self.size * (len(self.files) - 1)


def default_skips():
    env = os.environ
    out = [env.get("SystemRoot", r"C:\Windows"), env.get("ProgramFiles", ""), env.get("ProgramFiles(x86)", ""),
           env.get("ProgramW6432", ""), env.get("ProgramData", "")]
    if IS_WIN:
        drive = env.get("SystemDrive", "C:") + "\\"
        out += [os.path.join(drive, "$Recycle.Bin"), os.path.join(drive, "System Volume Information"),
                os.path.join(drive, "$WINDOWS.~BT"), os.path.join(drive, "$WinREAgent"), os.path.join(drive, "Recovery")]
    home = env.get("USERPROFILE") or os.path.expanduser("~")
    # AppData is apps' own data (caches, game files, Electron resources): a "duplicate"
    # there is usually needed by its app. Leftovers and quick wins handle AppData instead.
    out += [os.path.join(home, "AppData")]
    return [x for x in out if x]


def walk_files(roots, skip=(), progress=None, cancel=None, min_size=0):
    """Yield (path, size, mtime) for regular files. Skips links, junctions,
    cloud placeholders, system-attribute files and the `skip` folders."""
    skips = {os.path.normcase(os.path.normpath(s)) for s in skip if s}
    stack = [r for r in roots]
    n = 0
    last = 0.0
    while stack:
        d = stack.pop()
        if os.path.normcase(os.path.normpath(d)) in skips:
            continue
        try:
            it = os.scandir(d)
        except OSError:
            continue
        with it:
            for e in it:
                try:
                    if e.is_symlink():
                        continue
                    st = e.stat(follow_symlinks=False)
                    attrs = getattr(st, "st_file_attributes", 0)
                    if attrs & REPARSE:
                        continue
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                        continue
                    if attrs & (CLOUD_ATTRS | SYSTEM_ATTR):
                        continue
                    if st.st_size < min_size:
                        continue
                except OSError:
                    continue
                n += 1
                yield e.path, st.st_size, st.st_mtime
        if progress or cancel:
            now = time.monotonic()
            if now - last > 0.15:
                last = now
                if progress:
                    progress(f"{n:,} files · {d}".replace(",", " "))
                if cancel and cancel():
                    return


def large_files(roots, min_size=100 * 1000 ** 2, limit=2000, skip=(), progress=None, cancel=None):
    heap = []
    for path, size, mtime in walk_files(roots, skip, progress, cancel, min_size):
        item = (size, path, mtime)
        if len(heap) < limit:
            heapq.heappush(heap, item)
        elif size > heap[0][0]:
            heapq.heapreplace(heap, item)
    return [FileInfo(p, s, m) for s, p, m in sorted(heap, reverse=True)]


def _file_id(path):
    try:
        st = os.stat(path)          # os.stat (not scandir) fills st_ino / st_dev on Windows
        return (st.st_dev, st.st_ino) if st.st_ino else None
    except OSError:
        return None


def _partial(path, size):
    """Start, three points in the middle and the end: different files almost
    always differ here, so the slow full read is only needed for real twins."""
    h = hashlib.blake2b(digest_size=16)
    with open(path, "rb") as f:
        h.update(f.read(CHUNK))
        if size > 8 * CHUNK:
            for frac in (0.25, 0.5, 0.75):
                f.seek(int(size * frac))
                h.update(f.read(CHUNK))
        if size > CHUNK:            # with the start this covers files up to 2 * CHUNK completely
            f.seek(-CHUNK, os.SEEK_END)
            h.update(f.read(CHUNK))
    return h.digest()


def _full(path, cancel=None, progress=None):
    h = hashlib.blake2b(digest_size=32)
    done = 0
    last = time.monotonic()
    with open(path, "rb") as f:
        while True:
            b = f.read(4 * 1024 * 1024)
            if not b:
                break
            h.update(b)
            done += len(b)
            if cancel and cancel():
                raise InterruptedError
            if progress and time.monotonic() - last > 0.5:
                last = time.monotonic()
                progress(f"Comparing {os.path.basename(path)}… {done // 1000 ** 2:,} MB".replace(",", " "))
    return h.digest()


def duplicates(roots, min_size=1000 ** 2, skip=(), progress=None, cancel=None):
    """Groups of identical files, biggest waste first."""
    by_size = {}
    for path, size, mtime in walk_files(roots, skip, progress, cancel, max(min_size, 1)):
        by_size.setdefault(size, []).append((path, mtime))
    cands = [(s, lst) for s, lst in by_size.items() if len(lst) > 1]
    cands.sort(key=lambda t: -t[0] * (len(t[1]) - 1))
    groups = []
    total = len(cands)
    for gi, (size, lst) in enumerate(cands):
        if cancel and cancel():
            break
        if progress and gi % 20 == 0:
            progress(f"Comparing contents… {gi}/{total} size groups")
        # hard links are one file, not duplicates
        seen_ids = {}
        uniq = []
        for p, m in lst:
            fid = _file_id(p)
            if fid and fid in seen_ids:
                continue
            if fid:
                seen_ids[fid] = p
            uniq.append((p, m))
        if len(uniq) < 2:
            continue
        by_part = {}
        for p, m in uniq:
            try:
                by_part.setdefault(_partial(p, size), []).append((p, m))
            except OSError:
                continue
        for part_list in by_part.values():
            if len(part_list) < 2:
                continue
            if size <= 2 * CHUNK:            # already compared completely
                same = {b"": part_list}
            else:
                same = {}
                for p, m in part_list:
                    try:
                        same.setdefault(_full(p, cancel, progress), []).append((p, m))
                    except InterruptedError:
                        return finish(groups)
                    except OSError:
                        continue
            for lst2 in same.values():
                if len(lst2) > 1:
                    groups.append(DupGroup(size, [FileInfo(p, size, m) for p, m in sorted(lst2)]))
    return finish(groups)


def finish(groups):
    groups.sort(key=lambda g: -g.wasted)
    return groups


def auto_select(groups, rule="newest"):
    """Tick every copy except one per group. rule: keep newest | oldest |
    shortest path. Never ticks a whole group."""
    for g in groups:
        if rule == "oldest":
            keep = min(g.files, key=lambda f: f.mtime)
        elif rule == "shortest":
            keep = min(g.files, key=lambda f: (len(f.path), f.path))
        else:
            keep = max(g.files, key=lambda f: f.mtime)
        for f in g.files:
            f.checked = f is not keep
    return groups


def keeps_one(groups):
    """True when no group has every copy ticked (checked before deleting)."""
    return all(any(not f.checked for f in g.files) for g in groups)


def _unchanged(f):
    try:
        st = os.stat(f.path)
        return st.st_size == f.size and st.st_mtime == f.mtime
    except OSError:
        return False


def kept_copies_ok(groups):
    """True when every group about to lose copies still has one unticked copy on
    disk, unchanged since the scan."""
    return all(any(not f.checked and _unchanged(f) for f in g.files)
               for g in groups if any(f.checked for f in g.files))
