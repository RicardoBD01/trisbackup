# Exercise cycle integration behavior in an isolated test environment.
import contextlib
import json
import sqlite3
import tempfile
import threading
import uuid
import winreg
from datetime import datetime as D
from pathlib import Path
from unittest.mock import patch

from trisbackup.backup import cycle as cycle_module
from trisbackup.backup.cycle import cycle, startup, verified
from trisbackup.backup.engine import Backup, dt, key, sha
from trisbackup.cloud.accounts import gather

with tempfile.TemporaryDirectory() as d:
    base = Path(d)
    job = Backup(base, 5)
    b = "2026-01-01 12:00:00"
    e = "2026-01-01 12:05:00"
    vid = key("video")
    raw = job.raw / (key("file") + ".h26x")
    raw.write_bytes(b"test")
    p = base / "Videos" / "5min" / b[:10] / "120000_120500_abcdef01.mp4"
    p.parent.mkdir(parents=True)
    p.write_bytes(b"mp4")
    csv = p.with_suffix(".csv")
    csv.write_bytes(b"csv")
    with job.db:
        job.db.execute("insert into source values(?,?,?,?,?,?)", (raw.stem, b, e, 1, sha(raw), 4))
        job.db.execute(
            "insert into video values(?,?,?,?,?,?,?,?)",
            (vid, b, e, 5, str(p.relative_to(base)), sha(p), sha(csv), 0),
        )
    c = dict(
        name="Test",
        account="a",
        dir=d,
        id="c",
        mins=5,
        direct=True,
        start=b,
        user="test",
        ip="10.0.0.103",
    )
    (x,) = gather([c])[0].values()

    # Simulates the service that's replaced by the test.
    class Fake:
        # Uncover available files and their metadata.
        def inventory(self):
            return self.items

    client = Fake()
    client.items = {}
    for f in x["files"]:
        f.update(rid=f["path"], sum="abc", algo="md5")
        client.items[f["path"]] = dict(Size=f["size"], ID=f["rid"], Hashes={"md5": "abc"})
    with contextlib.closing(sqlite3.connect(base / "cloud.sqlite")) as db:
        db.execute("CREATE TABLE catalog(account,code,data)")
        db.execute("INSERT INTO catalog VALUES(?,?,?)", ("a", "c/" + vid, json.dumps(x)))
        db.commit()

    # Simulates the expiry of the meeting.
    def expire(preview=False):
        job.maintain(1, 0, D(2026, 1, 5), verified(base, c, job, client), preview)

    expire(True)
    assert p.exists()
    obj = client.items.pop(f["path"])
    expire()
    assert p.exists()
    client.items[f["path"]] = obj
    job.db.execute("update video set protected=1")
    job.db.commit()
    expire()
    assert p.exists()
    job.db.execute("update video set protected=0")
    job.db.commit()
    expire()
    assert not p.exists() and not raw.exists() and not csv.exists()
    job.db.close()
    print("Local: preview, missing remote, protection, removal OK")
    times = []

    # Synchronizes the fragments of the requested interval.
    def sync(self, ip, user, pw, start, until):
        times.append(start)
        return D(2026, 1, 4)

    # Performing at the background the task of cycle integration testing.
    def task():
        return cycle(base, None, [c], [], threading.Event(), print, print, secret=lambda c: "")

    with patch.object(Backup, "sync", sync):
        task()
        task()
    assert times == [dt(b), D(2026, 1, 3, 22)]
    with patch.object(Backup, "sync", side_effect=OSError("prueba sin red")):
        assert task()
    print("Persistent cursor and alert OK")
    # Exercise first launch without touching Windows' real startup settings.
    with patch.object(cycle_module, "RUN", "Software\\TrisBackupTest-" + uuid.uuid4().hex):
        try:
            assert not startup("sample.exe") and not startup("sample.exe", False)
            try:
                winreg.OpenKey(winreg.HKEY_CURRENT_USER, cycle_module.RUN).Close()
            except FileNotFoundError:
                pass
            else:
                raise AssertionError("Reading autostart created a registry key")
            assert startup("sample.exe", True) and startup("sample.exe")
            assert not startup("other.exe", False) and startup("sample.exe")
            assert not startup("sample.exe", False) and not startup("sample.exe")
        finally:
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, cycle_module.RUN)
    print("Start registration in isolated registry key OK")
