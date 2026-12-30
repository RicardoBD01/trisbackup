# Associate a camera with its cloud destination.

import re
import tempfile
import unicodedata
from pathlib import Path

from trisbackup.backup.engine import require
from trisbackup.messages import message_text

PART = r"[\w -]{1,64}"
FOLDER = rf"{PART}(?:/{PART}){{0,5}}"


# Determines the storage path of the target folder.
def folder(value):
    name = unicodedata.normalize("NFC", value.strip()).replace("\\", "/")
    if not name:
        return ""
    require(
        len(name) <= 160
        and re.fullmatch(FOLDER, name)
        and all(p.strip() == p and p.strip() for p in name.split("/")),
        message_text("destinations.use_up_to_subfolders_with_letters_numbers"),
    )
    return name


# Calculates the account and camera routes.
def routes(cams, accounts):
    active = {}
    for c in cams:
        require(
            c.get("direct", True),
            message_text("destinations.update_the_old_profile_for", after=" ")
            + c["name"]
            + message_text("destinations.using_camera_credentials", before=" "),
        )
        aid = c.get("account")
        require(
            aid and sum(a["id"] == aid for a in accounts) == 1,
            message_text("destinations.assign_a_valid_cloud_account_to", after=" ") + c["name"],
        )
        folder(c.get("cloud", ""))
        active.setdefault(aid, []).append(c)
    return [(a, active[a["id"]]) for a in accounts if a["id"] in active]


# Save the select range at the chosen destination.
def export(view, v, dest, stop=lambda: False):
    from trisbackup.cloud import catalog as lib
    from trisbackup.cloud.accounts import CloudAccount

    dest = Path(dest)
    require(
        v and v.get("ob") and not dest.exists() and dest.suffix.lower() == ".mp4",
        message_text("destinations.select_a_backup_and_a_new_mp"),
    )
    (a,) = [a for a in view.accounts if a["id"] == v["aid"]]
    f = v["ob"]["files"][0]
    require(
        lib.PAT.fullmatch(f["path"]) and f["rid"], message_text("destinations.invalid_backup_path")
    )
    r = CloudAccount(view.base, a, view.rc, stop)
    r.remote = message_text("authorization.account_trisbackup")
    lib.check(r, f)
    with tempfile.TemporaryDirectory(dir=dest.parent) as d:
        p = Path(d) / "video.mp4"
        r.call("copyto", r.remote + "/" + f["path"], p, "--immutable")
        algo, sig = r.signature(p)
        require(
            sig and sig == f["hashes"].get(algo) and p.stat().st_size == f["size"],
            message_text("destinations.content_mismatch"),
        )
        lib.check(r, f)
        require(
            not stop() and not dest.exists(),
            message_text("destinations.canceled_or_destination_already_exists"),
        )
        p.rename(dest)
    return f["size"]
