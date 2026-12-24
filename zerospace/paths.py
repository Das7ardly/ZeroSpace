import os
import sys
from pathlib import Path

from . import APP_NAME

IS_WIN = sys.platform == "win32"


def demo_mode() -> bool:
    return os.environ.get("ZEROSPACE_DEMO") == "1" or not IS_WIN


def data_dir() -> Path:
    override = os.environ.get("ZEROSPACE_DATA_DIR")
    if override:
        p = Path(override)
    elif IS_WIN:
        p = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
    else:
        p = Path.home() / ".local" / "share" / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def resource_path(rel: str) -> Path:
    """A file that ships with the program (packed exe) or lies in the source folder."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / rel


def system_tool(name: str) -> str:
    """Full path of one of Windows' own programs. ZeroSpace runs as administrator,
    so it must never pick up a file of the same name from another folder."""
    if not IS_WIN:
        return name
    root = os.environ.get("SystemRoot", r"C:\Windows")
    if name == "explorer.exe":
        return os.path.join(root, name)
    if name == "powershell.exe":
        return os.path.join(root, "System32", "WindowsPowerShell", "v1.0", name)
    return os.path.join(root, "System32", name)


def write_text_atomic(path: Path, text: str):
    """Write to a temporary file, then swap: a crash never leaves half a file."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
