"""What grew since an earlier scan. Qt-free.

After every finished scan the sizes of the larger folders and files are kept in a
small file (names and sizes only, on this PC only). Two scans are compared only when
both measured the same way, or the difference would show things that never changed.
"""
import gzip
import hashlib
import json
import os
import time
from dataclasses import dataclass, field

from .fmt import MB
from .paths import data_dir

MIN_SIZE = 50 * MB          # smaller folders are not kept
MIN_CHANGE = 100 * MB       # smaller changes are not shown
DEPTH = 6
KEEP_NEWEST, KEEP_DAYS = 5, 30


@dataclass
class Snapshot:
    when: float
    sizes: dict             # path below the scanned folder, parts joined by "/": bytes


@dataclass
class Change:
    path: tuple             # names below the scanned folder
    before: int             # 0 when it wasn't there or was smaller than MIN_SIZE
    after: int
    children: list = field(default_factory=list)

    @property
    def delta(self):
        return self.after - self.before


def sizes(res, min_size=MIN_SIZE, depth=DEPTH):
    """{path: size} of the larger folders and files of a scan, size on disk if measured."""
    out = {}

    def walk(node, base, level):
        for c in node.children or []:
            size = c.alloc if res.exact else c.size
            if size < min_size or (c.kind == "group" and not c.name.startswith("[System")):
                continue
            path = f"{base}{c.name}"
            out[path] = size
            if c.is_dir and level < depth:
                walk(c, path + "/", level + 1)
    walk(res.root, "", 1)
    return out


def _folder(res):
    key = f"{os.path.normcase(os.path.abspath(res.root.path()))}|{res.exact}|{res.method}"
    return data_dir() / "scans" / hashlib.sha1(key.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def _files(folder):
    """[(time, path)] newest first."""
    try:
        found = [(int(p.name.split(".")[0]), p) for p in folder.iterdir() if p.name.endswith(".json.gz")]
    except (OSError, ValueError):
        return []
    return sorted(found, reverse=True)


def _tidy(folder):
    """Keep the newest few and, of the older ones, the last of each day."""
    days = set()
    for i, (when, path) in enumerate(_files(folder)):
        day = time.strftime("%Y%m%d", time.localtime(when))
        if i >= KEEP_NEWEST and (day in days or len(days) >= KEEP_DAYS):
            path.unlink(missing_ok=True)
        days.add(day)


def save(res, when=None):
    if res.cancelled:
        return
    folder = _folder(res)
    folder.mkdir(parents=True, exist_ok=True)
    when = int(when or time.time())
    while (folder / f"{when}.json.gz").exists():       # a small folder can be scanned twice in a second
        when += 1
    target = folder / f"{when}.json.gz"
    tmp = target.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8", errors="surrogatepass") as f:
        json.dump({"root": res.root.path(), "sizes": sizes(res)}, f, ensure_ascii=False)
    os.replace(tmp, target)
    _tidy(folder)


def earlier(res):
    """Times of the earlier scans this one can be compared with, newest first."""
    return [when for when, _ in _files(_folder(res))]


def load(res, when):
    """Snapshot, or None when the file is missing or damaged."""
    try:
        with gzip.open(_folder(res) / f"{int(when)}.json.gz", "rt", encoding="utf-8", errors="surrogatepass") as f:
            found = json.load(f)["sizes"]
        return Snapshot(when, {str(k): int(v) for k, v in found.items()})
    except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError):
        return None


def best(times, now=None):
    """The scan to compare with first: the last one from an earlier day, so scanning
    twice in a row still shows what changed since yesterday. Else the last one."""
    today = time.strftime("%Y%m%d", time.localtime(now or time.time()))
    older = [t for t in times if time.strftime("%Y%m%d", time.localtime(t)) != today]
    return older[0] if older else times[0] if times else None


def compare(before, after, min_change=MIN_CHANGE):
    """[Change], largest first. A changed folder inside a changed folder is its child."""
    found = {}
    top = []
    for path in sorted(set(before) | set(after)):           # a folder sorts before what is in it
        c = Change(tuple(path.split("/")), before.get(path, 0), after.get(path, 0))
        if abs(c.delta) < min_change:
            continue
        found[c.path] = c
        for i in range(len(c.path) - 1, 0, -1):
            if c.path[:i] in found:
                found[c.path[:i]].children.append(c)
                break
        else:
            top.append(c)

    def order(changes):
        changes.sort(key=lambda c: -abs(c.delta))
        for c in changes:
            order(c.children)
    order(top)
    return top


def deepest(change):
    """Follow a change down while one child explains most of it: the place to look at."""
    while change.children and abs(change.children[0].delta) >= 0.8 * abs(change.delta) \
            and (change.children[0].delta > 0) == (change.delta > 0):
        change = change.children[0]
    return change
