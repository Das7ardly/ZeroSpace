"""Print one version's section of CHANGELOG.md. Run: python tools/release_notes.py 1.0.0"""
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
text = (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text(encoding="utf-8")
found = re.search(rf"^## {re.escape(sys.argv[1])}\b.*?\n(.*?)(?=^## |\Z)", text, re.S | re.M)
if not found:
    sys.exit(f"CHANGELOG.md has no section for {sys.argv[1]}")
print(found.group(1).strip())
