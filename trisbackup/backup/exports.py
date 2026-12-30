# Trigger imports when VMS finishes exporting a recording.

import re
import time
from pathlib import Path

from trisbackup.messages import message_text


# Gets an instant from the current status.
def snapshot(cams):
    from trisbackup.cameras import access as v

    ready = set()
    for c in cams:
        if (
            c.get("link41") not in (v.REMOTE, v.AUTO, v.BOTH)
            or not c.get("vms41")
            or not c.get("alias41")
        ):
            continue
        try:
            pattern = re.compile(
                re.escape(c["alias41"]) + r"_(?:1_\d{14}|0_\d{8}_\d{6})\.h265", re.I
            )
            for f in Path(c["vms41"]).glob("*.h265"):
                if f.is_symlink() or not pattern.fullmatch(f.name):
                    continue
                stat = f.stat()
                if stat.st_size and time.time() - stat.st_mtime >= 15:
                    ready.add((c["id"], f.name, stat.st_size, stat.st_mtime_ns))
        except OSError:
            pass
    return ready


# Watch changes that require an update of VMS exports.
def watch(cams):
    from trisbackup.cameras import access as v

    profiles = [c for c in cams if c.get("link41") in (v.REMOTE, v.AUTO, v.BOTH)]
    if not profiles:
        return None
    previous = snapshot(profiles)

    # Detects a change in selection and updates its status.
    def changed():
        return bool(snapshot(profiles) - previous)

    return changed


# Unwrite repeated references to the inventory.
def unique(items, check, log):
    # Just a repeated interval reading. Compare content before choosing.
    import hashlib

    # Calculates the print to compare contents.
    def digest(item):
        f, _, _, offset, n, stamp = item
        h = hashlib.sha256()
        with f.open("rb") as fp:
            fp.seek(offset)
            while n:
                check()
                chunk = fp.read(min(n, 1048576))
                if not chunk:
                    raise ValueError(message_text("exports.vms_truncated_clip"))
                h.update(chunk)
                n -= len(chunk)
        if f.stat().st_mtime_ns != stamp:
            raise ValueError(message_text("exports.vms_export_still_changing"))
        return h.digest()

    found = {}
    skips = 0
    conflicts = set()
    for item in items:
        _, b, e, _, n, _ = item
        if b not in found:
            found[b] = item
            continue
        other = found[b]
        if e != other[2] or n != other[4] or digest(item) != digest(other):
            conflicts.add(b)
        else:
            skips += 1
    if skips:
        log(message_text("exports.vms_duplicate_clips_skipped", f"{skips}"))
    if conflicts:
        raise ValueError(
            message_text("exports.vms_different_versions_of_the_same_interval", after=" ")
            + str(min(conflicts))
        )
    return [found[b] for b in sorted(found)]
