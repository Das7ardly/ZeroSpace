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
    base = getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)
    return Path(base) / rel
