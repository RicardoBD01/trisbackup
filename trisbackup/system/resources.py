# Locate bundled components in the workspace or installation.
import sys
from pathlib import Path


# Located rclone on the program installed, work source or distribution copy.
def rclone_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "rclone.exe"
    project = Path(__file__).resolve().parents[2]
    component = project / "components" / "rclone.exe"
    return component if component.is_file() else project.parent / "rclone.exe"
