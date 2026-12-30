# Test storage upgrades, collision handling, restart safety and stable cloud identifiers.
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from trisbackup.backup.batches import scope
from trisbackup.system.layout import prepare, signature


# Exercise an upgrade with linked camera data, a paused batch and a resumable upload.
def migrate(home):
    root = home / "TrisBackup"
    videos = home / "Videos"
    source = root / "Nube"
    cam = videos / "TrisBackup" / "Camara-abcdef"
    for folder in (
        source / "biblioteca14" / "account",
        source / "sesiones8",
        cam / "Originales",
        cam / "Tandas31" / "custom" / "Originales",
    ):
        folder.mkdir(parents=True)
    camera = dict(
        id="abcdef" + "1" * 26,
        dir=str(cam),
        name="DemoCam",
        account="account",
        start="2026-01-01 00:00:00",
    )
    data = dict(cams=[camera], accounts=[{"id": "account"}], language="en")
    data["consent"] = signature(data)
    (source / "perfiles.json").write_text(json.dumps(data))
    (source / "sesiones8" / "pending.bin").write_bytes(b"session")
    (source / "biblioteca14" / "account" / "indice.json").write_text("{}")
    (source / ("plan31-" + scope(camera) + ".json")).write_text("paused")
    for folder in (cam, cam / "Tandas31" / "custom"):
        (folder / "historial.sqlite").touch()
        (folder / "Originales" / "clip.h26x").write_bytes(b"unchanged")
    local = cam / "Tandas31" / "custom" / "Videos" / "video.mp4"
    remote = "user-folder/DemoCam/video.mp4"
    with closing(sqlite3.connect(source / "nube.sqlite")) as db, db:
        db.execute("create table catalog(account,code,data)")
        db.execute(
            "insert into catalog values(?,?,?)",
            (
                "account",
                "code",
                json.dumps(dict(files=[dict(local=str(local), path=remote, rid="same")])),
            ),
        )
    dest = prepare(root, videos)
    assert prepare(root, videos) == dest == root / "Cloud"
    stored = json.loads((dest / "profiles.json").read_text())
    new = stored["cams"][0]
    assert signature(stored) == stored["consent"] and scope(camera) == scope(new)
    assert stored["language"] == "en" and new["name"] == "DemoCam"
    assert (dest / "library/account/index.json").exists()
    assert (dest / "sessions/pending.bin").read_bytes() == b"session"
    assert (dest / ("plan-" + scope(new) + ".json")).read_text() == "paused"
    batch = Path(new["dir"]) / "Batches" / "custom"
    assert (batch / "history.sqlite").is_file() and (
        batch / "Originals" / "clip.h26x"
    ).read_bytes() == b"unchanged"
    with closing(sqlite3.connect(dest / "cloud.sqlite")) as db:
        entry = json.loads(db.execute("select data from catalog").fetchone()[0])["files"][0]
        assert entry == dict(local=str(batch / "Videos/video.mp4"), path=remote, rid="same")


# Verify no files are merged or overwritten when old and new names coexist.
def collision(home):
    base = home / "Nube"
    base.mkdir(parents=True)
    (base / "perfiles.json").write_text("first")
    (base / "profiles.json").write_text("second")
    try:
        prepare(home)
    except FileExistsError:
        assert (home / "Cloud/perfiles.json").read_text() == "first"
        assert (home / "Cloud/profiles.json").read_text() == "second"
    else:
        raise AssertionError("Conflict not reported")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        migrate(root / "upgrade")
        collision(root / "conflict")
        assert prepare(root / "new").name == "Cloud"
