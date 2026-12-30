# Exercise index behavior in an isolated test environment.

import contextlib
import hashlib
import sqlite3
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from trisbackup.backup.cycle import cycle, retry_due
from trisbackup.backup.engine import key, sha
from trisbackup.backup.retries import Agenda, Deferred
from trisbackup.cloud.accounts import CloudAccount
from trisbackup.cloud.sessions import Upload


# Simulates the service that's replaced by the test.
class Stub(CloudAccount):
    # Initialize this object's state and dependencies.
    def __init__(self, base, a):
        self.ac = a
        self.remote = "cuenta:TrisBackup/" + a["id"]
        self.conf = base / "mock.conf"
        self.objs = {}
        self.sends = []
        self.failed = False

    # Uncover available files and their metadata.
    def inventory(self):
        return {
            k: dict(ID=k, Size=len(b), ModTime="1", Hashes={"local": hashlib.sha256(b).hexdigest()})
            for k, b in self.objs.items()
        }

    # Check the metadata from a destination file.
    def stat(self, k):
        return self.inventory()[k]

    # Identifies the configuration with which the backup was authorized.
    def signature(self, p):
        return "local", sha(p)

    # Calculates the print to compare contents.
    def digest(self, k):
        if k.endswith(".csv") and not self.failed:
            self.failed = True
            raise RuntimeError("rclone · hashsum · código 3")
        return hashlib.sha256(self.objs[k]).hexdigest()

    # Executs the operation of the indicator test and communicates its result.
    def _run(self, command, p, target, *args):
        k = target.removeprefix(self.remote + "/")
        assert (
            command == "copyto"
            and k.endswith(".csv")
            and k not in self.objs
            and "--immutable" in args
        )
        self.objs[k] = p.read_bytes()
        self.sends.append(k)

    # Withdraw only the selected elements from the indicator test.
    def remove(self, k):
        raise AssertionError("retiro")


with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    p = base / "uno.mp4"
    p.write_bytes(b"video")
    q = p.with_suffix(".csv")
    q.write_text("evento")
    with contextlib.closing(sqlite3.connect(base / "history.sqlite")) as db:
        db.execute("CREATE TABLE video(id,b,e,minutes,path,hash,csvhash,protected)")
        db.execute(
            "INSERT INTO video VALUES(?,?,?,?,?,?,?,?)",
            (
                key("uno"),
                "2026-12-25 00:00:00",
                "2026-12-25 01:00:00",
                60,
                p.name,
                sha(p),
                sha(q),
                0,
            ),
        )
        db.commit()
    a = dict(id="demo", days=0, gb=0, alias="demo", provider="drive")
    cam = dict(id="cam", name="cam", dir=str(base), mins=60, direct=False, account="demo")
    client = Stub(base, a)

    # Prepare an incomplete catalog of the test.
    def seed(u):
        if u.k.endswith(".csv"):
            raise Deferred("límite")
        client.objs[u.k] = u.p.read_bytes()

    active = [(a, [cam])]

    # Creates an instance for the requested operation.
    def factory(*args):
        return client

    # Replace the outside action with an without effect call.
    def noop(*args):
        pass

    stop = threading.Event()
    with patch("time.time", return_value=1000), patch.object(Upload, "run", seed):
        assert cycle(base, None, [cam], active, stop, noop, noop, False, False, factory=factory)
    assert len(client.objs) == 1 and Agenda(base).all()["demo"] == (1, 1060)
    with patch("time.time", return_value=1061):
        assert retry_due(base, None, active, stop, noop, noop, False, factory)
    assert len(client.sends) == 1 and Agenda(base).all()["demo"] == (2, 1181)
    with patch("time.time", return_value=1182):
        assert not retry_due(base, None, active, stop, noop, noop, False, factory)
    assert not Agenda(base).all() and len(client.objs) == 2 and len(client.sends) == 1
    assert not cycle(base, None, [cam], active, stop, noop, noop, False, False, factory=factory)
    assert len(client.sends) == 1
    print("CSV publicado, verificación interrumpida y confirmación sin reenvío OK")
