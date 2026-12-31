# Read the release number from the bundled version file.
from pathlib import Path

root = Path(__file__).resolve().parents[1]
RELEASE = (root / "VERSION").read_text(encoding="utf-8-sig").strip()


# Display the initial stable release as 1.0 while retaining its exact tag for updates.
def display_version(release):
    return "1.0" if release == "1.0.0" else release


VERSION = display_version(RELEASE)


# Keep Windows Installer upgrade ordering above the earlier sequential builds.
def installer_version(release):
    parts = [int(field) for field in release.split(".")]
    if len(parts) not in (2, 3) or not 1 <= parts[0] <= 190 or parts[1] > 255:
        raise ValueError(release)
    patch = parts[2] if len(parts) == 3 else 0
    # Build 66.0.0 was distributed as a preview. Reserve it for existing installations.
    if parts[:2] == [1, 0] and len(parts) == 3:
        patch += 1
    if not 0 <= patch <= 65535 or parts[1] < 0:
        raise ValueError(release)
    return f"{65 + parts[0]}.{parts[1]}.{patch}"
