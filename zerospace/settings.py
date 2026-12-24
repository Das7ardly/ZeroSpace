"""Small JSON settings file in the data folder."""
import json
from dataclasses import dataclass, asdict, fields

from .paths import data_dir, write_text_atomic


@dataclass
class Settings:
    restore_point_before_uninstall: bool = True
    allow_many_restore_points: bool = True
    quiet_uninstall: bool = False
    deep_registry: bool = True
    exact_sizes: bool = True
    window_geometry: str = ""      # Qt saveGeometry, base64
    map_style: str = "bubbles"     # Disk space map: bubbles | tiles

    @classmethod
    def load(cls):
        try:
            raw = json.loads((data_dir() / "settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in raw.items() if k in names})

    def save(self):
        write_text_atomic(data_dir() / "settings.json", json.dumps(asdict(self), indent=1))


SETTINGS = Settings.load()
