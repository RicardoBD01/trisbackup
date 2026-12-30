# Exercise multiple accounts behavior in an isolated test environment.


import hashlib
import tempfile
import threading
import time
from datetime import timedelta as T
from pathlib import Path
from unittest.mock import patch

from trisbackup.backup.cycle import cycle
from trisbackup.backup.engine import Backup, key, sha
from trisbackup.cloud import catalog as lib
from trisbackup.cloud import destinations as route
from trisbackup.playback import calendar as viewer_window


# Simulates the service that's replaced by the test.
class Fake:
    # That's an interference with the test work.
    def stop(self):
        return False

    # Initialize this object's state and dependencies.
    def __init__(self, a):
        self.ac = a
        self.files = {}
        self.remote = ""
        self.writes = 0

    # Identifies the configuration with which the backup was authorized.
    def signature(self, p):
        return "sha256", sha(p)

    # Check the metadata from a destination file.
    def stat(self, k):
        buf = self.files[k]
        return dict(
            Size=len(buf), ID=k, ModTime="t", Hashes=dict(sha256=hashlib.sha256(buf).hexdigest())
        )

    # Uncover available files and their metadata.
    def inventory(self):
        prefix = self.ac["id"] + "/" if self.remote == "cuenta:TrisBackup" else ""
        return {prefix + k: self.stat(k) for k in self.files}

    # Transfer the file and check its final status.
    def upload(self, p, k):
        assert k not in self.files
        self.writes += 1
        time.sleep(0.38)
        self.meter(p.stat().st_size // 2)
        self.files[k] = p.read_bytes()
        self.meter(p.stat().st_size)

    # Run the account command with your settings.
    def call(self, *args):
        return "{}"

    # Executs and communicates its result with the operation of the several account test.
    def _run(self, cmd, path, *a, **kw):
        assert cmd == "cat"
        return self.files[path.split("/", 2)[2]]


# Synchronizes the fragments of the requested interval.
def sync(job, ip, user, secret, b, until):
    p = Path(folders[ip]) / "test.mp4"
    e = b + T(minutes=60)
    p.write_bytes(ip.encode() * 500)
    q = p.with_suffix(".csv")
    q.write_text(
        f"Desde cámara,Hasta cámara,Inicio MP4 (s),Fin MP4 (s),Tipo\n{b},{e},0,3600,Movimiento\n",
        encoding="utf8",
    )
    with job.db:
        job.db.execute(
            "INSERT OR IGNORE INTO video VALUES(?,?,?,?,?,?,?,?)",
            (key(ip), str(b), str(e), 60, p.name, sha(p), sha(q), 0),
        )
    job.ready()
    return e


with tempfile.TemporaryDirectory() as d:
    base = Path(d)
    accounts = []
    cams = []
    clients = {}
    folders = {}
    events = []
    logs = []
    for i, provider in enumerate(["drive", "onedrive"]):
        aid = str(i) * 32
        a = dict(id=aid, provider=provider, alias=provider, days=0, gb=0)
        accounts.append(a)
        clients[aid] = Fake(a)
        ip = "192.168.9." + str(i + 10)
        folders[ip] = str(base / str(i))
        cams.append(
            dict(
                id=key(ip)[:32],
                name="Cam" + str(i),
                ip=ip,
                dir=folders[ip],
                user="demo",
                mins=60,
                start="2026-12-24 12:00:00",
                account=aid,
                cloud="Mi casa/Área " + str(i),
                direct=True,
            )
        )
    for path in ["../a", "/a", "a//b", "C:/foo", "a/../b", "a/ /x"]:
        try:
            route.folder(path)
            raise AssertionError(path)
        except ValueError:
            pass
    for changes in [dict(account=""), dict(account=["0" * 32]), dict(direct=False)]:
        try:
            route.routes([dict(cams[0], **changes)], accounts)
            raise AssertionError()
        except ValueError:
            pass

    # Executs and communicates its result with the operation of the several account test.
    def run():
        with patch.object(Backup, "sync", sync):
            errors = cycle(
                base,
                None,
                cams,
                route.routes(cams, accounts),
                threading.Event(),
                logs.append,
                events.append,
                prevent=False,
                factory=lambda b, a, *args: clients[a["id"]],
                secret=lambda c: "demo",
                allow_cleanup=False,
            )
            assert not errors, (errors, logs)

    run()
    from trisbackup.ui import state as state_module

    stamp = state_module.latest(base, accounts, cams)
    assert stamp and "fin del video" not in stamp, stamp
    run()
    assert state_module.latest(base, accounts, cams) == stamp
    pairs = [e["pair28"] for e in events if "pair28" in e]
    assert len(pairs) == len(set(pairs)) == 2, pairs
    files = [e for e in events if e.get("kind") == "upload-file" and not e.get("checking")]
    assert len(files) == 8 and sum(bool(x.get("verified")) for x in files) == 4, events
    assert any(0 < e.get("pct", 0) < 100 for e in events)
    assert viewer_window.catalog(None) == ([], {}, {}) and not lib.records(base, accounts)
    for c in cams:
        r = clients[c["account"]]
        assert r.writes == len(r.files) == 2 and all(
            k.startswith(c["cloud"] + "/" + c["name"] + "_") for k in r.files
        )
        assert (
            len(
                [x for x in files if x.get("camera") == c["name"] and x["account"] == r.ac["alias"]]
            )
            == 2
        )
        lib.rebuild(base, r)
        (v,) = lib.records(base, [r.ac])
        assert (
            v["scope"] == c["cloud"]
            and v["camera"] == c["name"]
            and v["moves"] == 1
            and v["p"] is None
        )
        r.files.pop(next(k for k in r.files if k.endswith(".mp4")))
        lib.rebuild(base, r)
        assert not lib.records(base, [r.ac])
    print(
        "OK 2 perfiles, 2 ciclos, 4 archivos verificados, sin duplicados, sin acceso a originales en biblioteca"
    )
