# Identify cloud sources without exposing account credentials.

import re
import shutil
import tempfile
from pathlib import Path

from trisbackup.backup.engine import require, sha
from trisbackup.cloud.accounts import CloudAccount
from trisbackup.messages import message_text


# Issuance and cackment.
def cachekey(v):
    return (
        v["aid"],
        v.get("scope", ""),
        tuple(
            (o["path"], o["rid"], o["sha"], o.get("modified"), o["size"]) for o in v["ob"]["files"]
        ),
    )


# Gets the requested data from the verified copy.
def fetch(view, v, root, stop):
    (a,) = [a for a in view.accounts if a["id"] == v["aid"]]
    require(
        v.get("ob") and a["provider"] in ("drive", "onedrive"),
        message_text("origin.select_a_cloud_backup"),
    )
    remote = CloudAccount(view.base, a, view.rc, stop)
    scope = v.get("scope")
    if scope:
        require(
            re.fullmatch(r"(Ensayo11|Parcial11)_[a-f0-9]{12}", scope),
            message_text("origin.invalid_test_folder"),
        )
        remote.remote += "/" + scope
    folder = Path(tempfile.mkdtemp(dir=root))
    try:
        ob = v["ob"]
        require(
            shutil.disk_usage(folder).free > ob["size"] + 50000000,
            message_text("origin.not_enough_space"),
        )
        for f, ext in zip(ob["files"], (".mp4", ".csv"), strict=True):
            path = f["path"]
            dest = folder / ("video" + ext)
            require(
                re.fullmatch(r"[A-Za-z0-9_-]+/\d{4}-\d\d-\d\d/[A-Za-z0-9_-]+\.(mp4|csv)", path)
                and path.endswith(ext),
                message_text("origin.incorrect_path"),
            )
            meta = remote.stat(path)
            require(
                f.get("rid") and meta["ID"] == f["rid"] and meta["Size"] == f["size"],
                message_text("origin.cloud_object_changed"),
            )
            remote.call("copyto", remote.remote + "/" + path, dest, "--immutable")
            require(
                dest.stat().st_size == f["size"] and sha(dest) == f["sha"],
                message_text("origin.integrity_check_failed"),
            )
        return folder / "video.mp4"
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


# Prepare the label that identifies the selection.
def label(a):
    return (
        (
            message_text("folders.google_drive")
            if a["provider"] == "drive"
            else message_text("folders.onedrive")
        )
        + " · "
        + a["alias"]
    )
