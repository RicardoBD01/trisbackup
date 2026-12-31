# Plan and verify cloud cleanup operations.


import contextlib
import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import win32cred as cred

from trisbackup.backup.engine import require
from trisbackup.cloud import catalog as lib
from trisbackup.messages import message_text


# Relays data maintenance status.
def reset(base, profiles, full=False, disable=None, forget=None):
    base = Path(base)
    config = base / "profiles.json"
    require(
        not base.is_symlink() and not base.is_junction(),
        message_text("maintenance.invalid_settings_location"),
    )
    for row in profiles["accounts"] + profiles["cams"]:
        require(
            re.fullmatch("[a-f0-9]{32}", row["id"]),
            message_text("maintenance.unrecognized_profile"),
        )
    files = [base / "appearance.json", base / "player.json"]
    if full:
        for a in profiles["accounts"]:
            files.extend(
                base / (a["id"] + ext) for ext in (".conf", ".dpapi", ".oauth", ".access.json")
            )
    for f in files + [config]:
        require(
            not f.is_symlink() and (not f.exists() or f.is_file()),
            message_text("maintenance.invalid_configuration_file"),
        )
    (disable or disable_start)()
    replacement = dict(
        cams=[] if full else profiles["cams"],
        accounts=[] if full else profiles["accounts"],
        interval=10,
        consent="",
        prevent=True,
        sound=True,
    )
    if full:
        for c in profiles["cams"]:
            if c.get("direct"):
                try:
                    (forget or forget_camera)("TrisBackup4/" + c["id"])
                except Exception as e:
                    if getattr(e, "winerror", None) != 1168:
                        raise
    for f in files:
        f.unlink(missing_ok=True)
    lib.atomic(config, replacement)
    return replacement


# Withdraw the autostart of the application.
def disable_start():
    import winreg

    from trisbackup.backup.cycle import RUN

    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE
    ) as key:
        try:
            value = winreg.QueryValueEx(key, "TrisBackup5")[0]
        except FileNotFoundError:
            return
        if re.fullmatch(r'"[^"]*[\\/]TrisBackup[0-9]*\.exe" --automatico', value, re.I):
            winreg.DeleteValue(key, "TrisBackup5")


# Remove local profile and reference from the camera.
def forget_camera(name):
    cred.CredDelete(name, cred.CRED_TYPE_GENERIC, 0)


# Select elements that meet the conditions of the operation.
def candidates(base, a):
    idx = lib.read(lib.folder(base, a) / "index.json")
    return [dict(entry=x, aid=a["id"], provider=a["provider"]) for x in idx.get("entries", [])]


# Validate the entry before using it for data maintenance.
def validate(a, item):
    require(
        item["aid"] == a["id"]
        and item["provider"] == a["provider"]
        and a["provider"] in ("drive", "onedrive"),
        message_text("maintenance.account_changed"),
    )
    fs = item["entry"]["files"]
    require(len(fs) == 2, message_text("maintenance.both_the_video_and_its_index_are"))
    p = fs[0]["path"]
    require(
        lib.PAT.fullmatch(p) and fs[1]["path"] == p[:-4] + ".csv",
        message_text("maintenance.unknown_path"),
    )
    require(
        all(f.get("rid") and f["size"] > 0 for f in fs) and fs[0]["rid"] != fs[1]["rid"],
        message_text("maintenance.invalid_identity"),
    )
    return fs


# Check the copies for protection against deletion.
def protected(base, cams, a):
    locked = set()
    if (base / "cloud.sqlite").exists():
        with contextlib.closing(
            sqlite3.connect((base / "cloud.sqlite").as_uri() + "?mode=ro", uri=True)
        ) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='catalog'").fetchone():
                for (raw,) in db.execute("SELECT data FROM catalog WHERE account=?", (a["id"],)):
                    x = json.loads(raw)
                    if x.get("protect"):
                        locked.add(x["files"][0]["path"])
    for cam in cams:
        if cam.get("account") != a["id"]:
            continue
        path = Path(cam["dir"]).resolve() / "history.sqlite"
        if not path.exists():
            require(
                path.parent.is_dir(),
                message_text("maintenance.cannot_verify_local_camera_protection"),
            )
            continue
        with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            for (vid,) in db.execute("SELECT id FROM video WHERE protected=1"):
                locked.add((cam["id"][:8], vid[:16]))
    return locked


# Save the mark associated with the item.
def mark(base, a, pair):
    # To exclude only the source that can re-publish this same route.
    folder, relative = pair[0]["path"].split("/", 1)
    if folder != a["id"]:
        return
    with contextlib.closing(sqlite3.connect(base / "cloud.sqlite")) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS retired21(account TEXT,path TEXT, PRIMARY KEY(account,path))"
        )
        db.execute("INSERT OR IGNORE INTO retired21 VALUES(?,?)", (a["id"], relative))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='catalog'").fetchone():
            for code, raw in db.execute(
                "SELECT code,data FROM catalog WHERE account=?", (a["id"],)
            ).fetchall():
                if json.loads(raw)["files"][0]["path"] == relative:
                    db.execute("DELETE FROM catalog WHERE account=? AND code=?", (a["id"], code))


# Contracts the remote identifier before applying changes.
def confirm_identity(f, remote):
    require(
        remote
        and remote.get("ID") == f["rid"]
        and remote.get("ModTime") == f["modified"]
        and remote.get("Size") == f["size"]
        and remote.get("Hashes", {}) == f["hashes"],
        message_text("maintenance.backup_changed_refresh_the_library_and_check"),
    )


# Snapshot the exact account, camera directory and recordings shown in the library.
@dataclass(frozen=True)
class CameraFolder:
    account: str
    profile: str
    name: str
    directory: str
    paths: frozenset[str]

    # Validate both the owner and the full directory, including historical subfolders.
    def contains(self, path):
        match = lib.PAT.fullmatch(path)
        return bool(
            match
            and match[1] == self.account
            and match[4] == self.profile
            and path.rsplit("/", 2)[0] == self.directory
        )

    # Refuse an incomplete, ambiguous or stale preview before asking for consent.
    def items(self, base, account):
        require(account["id"] == self.account, message_text("maintenance.account_changed"))
        items = [
            x for x in candidates(base, account) if self.contains(x["entry"]["files"][0]["path"])
        ]
        self.check(account, items)
        return items

    # Bind the approval to exactly the listed MP4 and CSV pairs across every page.
    def check(self, account, items):
        paths = [validate(account, item)[0]["path"] for item in items]
        require(
            account["id"] == self.account
            and paths
            and all(self.contains(p) for p in paths)
            and len(paths) == len(self.paths)
            and set(paths) == self.paths,
            message_text("library.changed"),
        )


# Withdraw only select data maintenance elements.
def remove(base, remote, items, cams, notify, scope=None):
    a = remote.ac
    require(bool(items), message_text("maintenance.no_selection"))
    if scope is not None:
        scope.check(a, items)
    root = lib.folder(base, a)
    idx = lib.read(root / "index.json")
    indexed = {x["files"][0]["path"]: x for x in idx.get("entries", [])}
    locks = protected(base, cams, a)
    pairs = []
    seen = set()
    for item in items:
        fs = validate(a, item)
        p = fs[0]["path"]
        m = lib.PAT.fullmatch(p)
        require(
            indexed.get(p) == item["entry"] and p not in seen,
            message_text("maintenance.duplicate_or_outdated_selection"),
        )
        require(
            p.split("/", 1)[1] not in locks and (m[4], m[8]) not in locks,
            message_text("maintenance.selection_includes_a_protected_video"),
        )
        seen.add(p)
        pairs.append(fs)
    remote.remote = message_text("authorization.account_trisbackup")
    notify(message_text("maintenance.checking_ids_sizes_and_checksums"))
    inv = remote.inventory()
    if scope is not None:
        present = {p for p in inv if scope.contains(p)}
        require(present == scope.paths, message_text("library.changed"))
    for pair in pairs:
        for f in pair:
            confirm_identity(f, inv.get(f["path"]))
    flag = "--drive-use-trash=true" if a["provider"] == "drive" else "--onedrive-hard-delete=false"
    for i, pair in enumerate(pairs):
        p = pair[0]["path"]
        notify(message_text("maintenance.moving_to_trash", f"{i + 1}", f"{len(pairs)}"))
        for f in pair:
            confirm_identity(f, remote.stat(f["path"]))
        for j, f in enumerate(pair):
            if remote.stop():
                raise InterruptedError()
            if j:
                confirm_identity(f, remote.stat(f["path"]))
            remote.call(
                "deletefile",
                remote.remote + "/" + f["path"],
                flag,
                "--retries",
                "1",
                "--low-level-retries",
                "1",
            )
            if not j:
                mark(base, a, pair)
                indexed.pop(p)
                idx["entries"] = list(indexed.values())
                idx.setdefault("missing", []).append(pair[1]["path"])
                lib.atomic(root / "index.json", idx)
        idx["missing"].remove(pair[1]["path"])
        idx["app"] = max(0, idx.get("app", 0) - sum(x["size"] for x in pair))
        lib.atomic(root / "index.json", idx)
    final = remote.inventory()
    require(
        not any(f["path"] in final for pair in pairs for f in pair),
        message_text("maintenance.check_the_catalog_the_provider_still_lists"),
    )
    return len(pairs)
