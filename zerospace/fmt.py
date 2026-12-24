"""Formatting and file categories. Qt-free."""
import time
from functools import lru_cache

KB, MB, GB, TB = 1000, 1000 ** 2, 1000 ** 3, 1000 ** 4


def size(n: float) -> str:
    if n is None or n < 0:
        return "?"
    if n >= TB:
        return f"{n / TB:.2f} TB"
    if n >= GB:
        return f"{n / GB:.1f} GB"
    if n >= MB:
        return f"{n / MB:.0f} MB"
    if n >= KB:
        return f"{n / KB:.0f} KB"
    return f"{int(n)} B"


def count(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def date(ts) -> str:
    if not ts:
        return ""
    return time.strftime("%d.%m.%Y", time.localtime(ts))


def ago(ts, now=None) -> str:
    if not ts:
        return ""
    now = now or time.time()
    d = (now - ts) / 86400
    if d < 1:
        return "today"
    if d < 2:
        return "yesterday"
    if d < 14:
        return f"{int(d)} days ago"
    if d < 60:
        return f"{int(d // 7)} weeks ago"
    if d < 365:
        return f"{int(d // 30)} months ago"
    y = int(d // 365)
    return "1 year ago" if y == 1 else f"{y} years ago"


CATEGORIES = {
    "video": ("Video", ".mp4 .mkv .avi .mov .wmv .webm .m4v .ts .m2ts .flv .mpg .mpeg .vob .prproj .braw .r3d"),
    "audio": ("Audio", ".mp3 .flac .wav .aac .m4a .ogg .opus .wma .ac3 .dts .eac3 .mka"),
    "image": ("Images", ".jpg .jpeg .png .gif .bmp .tif .tiff .webp .heic .raw .cr2 .cr3 .nef .arw .dng .psd .ai .svg .ico"),
    "archive": ("Archives & installers", ".zip .rar .7z .tar .gz .bz2 .xz .iso .img .msi .msix .appx .cab .zst"),
    "doc": ("Documents", ".pdf .doc .docx .xls .xlsx .ppt .pptx .txt .csv .odt .ods .rtf .md .epub .srt .ass .sub"),
    "app": ("Programs", ".exe .dll .sys .so .pak .dat .bin .jar .pyd .node .asar .ocx"),
    "game": ("Game data", ".pak .ucas .utoc .bundle .assets .vpk .forge .bsa .ba2 .archive"),
    "cache": ("Caches, logs & temp", ".tmp .log .etl .dmp .cache .bak .old .temp .db-wal"),
    "system": ("System", ".sys .mui .cat .manifest .evtx .wim .esd"),
    "other": ("Other", ""),
}
CAT_COLOR = {
    "video": "#5b8def", "audio": "#45b3be", "image": "#a874e0", "archive": "#e3a33b",
    "doc": "#3fa7a0", "app": "#49B265", "game": "#d9669b", "cache": "#b0885a",
    "system": "#7a838c", "other": "#4b525a",
}
AGE_COLOR = ["#49B265", "#86b552", "#c9a13e", "#e07b3b", "#e5534b"]  # week, month, 6 months, year, older
AGE_LABEL = ["This week", "This month", "Last 6 months", "Last year", "Older than a year"]

EXT = {}
for _key, (_label, _exts) in CATEGORIES.items():
    for _e in _exts.split():
        EXT.setdefault(_e, _key)
SYSTEM_FILES = {"pagefile.sys", "hiberfil.sys", "swapfile.sys", "memory.dmp"}


@lru_cache(maxsize=4096)
def _ext_category(ext):
    return EXT.get(ext.lower(), "other")


def category(name: str) -> str:
    low = name.lower()
    if low in SYSTEM_FILES:
        return "system"
    dot = low.rfind(".")
    if dot <= 0:
        return "other"
    return EXT.get(low[dot:], "other")


def age_bucket(mtime, now=None) -> int:
    if not mtime:
        return 4
    d = ((now or time.time()) - mtime) / 86400
    if d < 7:
        return 0
    if d < 31:
        return 1
    if d < 183:
        return 2
    if d < 366:
        return 3
    return 4
