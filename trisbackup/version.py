# Read the release number from the bundled version file.
from pathlib import Path

root = Path(__file__).resolve().parents[1]
VERSION = (root / "VERSION").read_text(encoding="utf-8-sig").strip()
