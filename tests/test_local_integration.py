# Exercise local integration behavior in an isolated test environment.
import contextlib
import sqlite3
import tempfile
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path

from trisbackup.backup.engine import Backup, key, sha
from trisbackup.cloud.accounts import CloudAccount, reconcile
from trisbackup.system.resources import rclone_path


# Simulates the service that's replaced by the test.
class Local(CloudAccount):
    # Check the metadata from a destination file.
    def stat(self, k):
        return dict(super().stat(k), ID=k)

    # Uncover available files and their metadata.
    def inventory(self):
        return {k: dict(v, ID=k) for k, v in super().inventory().items()}


with tempfile.TemporaryDirectory() as d:
    base = Path(d).resolve()
    rc = rclone_path()
    cams = []
    for i in range(2):
        p = base / str(i)
        job = Backup(p)
        cam = dict(name="Cam" + str(i), id=str(i), dir=str(p), mins=60)
        cams.append(cam)
        f = p / "x.mp4"
        f.write_bytes(bytes([i]) * 600)
        csv = f.with_suffix(".csv")
        csv.write_bytes(b"movimiento")
        b = D(2026, 12, 17 + 6 * i)
        job.db.execute(
            "INSERT INTO video VALUES(?,?,?,?,?,?,?,?)",
            (key("id"), str(b), str(b + T(hours=1)), 60, f.name, sha(f), sha(csv), 0),
        )
        job.db.commit()
        job.db.close()
    for provider in ["drive", "onedrive"]:
        a = dict(id=provider, provider=provider, days=0, gb=0, alias=provider)
        r = Local(base, a, rc)
        r.call("config", "create", "cuenta", "local", "--no-output")
        target = base / provider
        r.remote = "cuenta:" + target.as_posix()

        # Synchronizes the fragments of the requested interval.
        def sync(preview=False):
            return reconcile(base, a, cams, r, lambda x: None, preview, True, now=D(2026, 12, 25))

        assert sync(True) == (4, 0) and not target.exists()
        original = r.upload

        # Searches and communicates the case to the complainant.
        def fail(p, k):
            if k.endswith(".csv"):
                raise InterruptedError()
            original(p, k)

        r.upload = fail
        try:
            sync()
            raise AssertionError()
        except InterruptedError:
            pass
        r.upload = original
        assert sync() == (3, 0)
        assert sync() == (0, 0)
        print(provider, "resume, preview, hashes, dedupe OK")
        other = target / "other.txt"
        other.write_text("other")
        a["gb"] = 0.000001
        assert sync(True) == (0, 2)
        a.update(days=5, gb=0)
        assert sync(True) == (0, 2)
        with contextlib.closing(sqlite3.connect(base / "0" / "history.sqlite")) as db:
            db.execute("UPDATE video SET protected=1")
            db.commit()
            assert sync() == (0, 0)
            db.execute("UPDATE video SET protected=0")
            db.commit()
        assert sync() == (0, 2) and other.exists()
        f = next(target.rglob("*.mp4"))
        f.write_bytes(b"X" * 600)
        a["days"] = 1
        try:
            sync()
            raise AssertionError()
        except ValueError as e:
            assert "modificada" in str(e)
        assert f.exists() and other.exists()
        print(provider, "shared cap, expiry, protected, modified, unrelated OK")
