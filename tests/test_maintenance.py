# Exercise maintenance behavior in an isolated test environment.
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from trisbackup.backup.engine import Backup, key, sha
from trisbackup.cloud import catalog as lib
from trisbackup.cloud.accounts import reconcile
from trisbackup.cloud.maintenance import candidates, remove, reset


# Simulates the service that's replaced by the test.
class Fake:
    # Initialize this object's state and dependencies.
    def __init__(self, a, files):
        self.ac = a
        self.objects = {
            f["path"]: dict(ID=f["rid"], Size=32, ModTime="date", Hashes={}) for f in files
        }
        self.calls = []
        self.stop = lambda: False

    # Uncover available files and their metadata.
    def inventory(self):
        return self.objects.copy()

    # Check the metadata from a destination file.
    def stat(self, p):
        return self.objects[p]

    # Run the account command with your settings.
    def call(self, verb, path, flag, *opts):
        assert verb == "deletefile" and path.startswith("cuenta:TrisBackup/")
        assert flag == (
            "--drive-use-trash=true"
            if self.ac["provider"] == "drive"
            else "--onedrive-hard-delete=false"
        )
        del self.objects[path[len("cuenta:TrisBackup/") :]]
        self.calls.append(path)


# Executs maintenance test operation and communicates its result.
def run(base, provider):
    a = dict(id="a" * 32, alias="demo", days=0, gb=0, provider=provider)
    cam = dict(id="b" * 32, name="Entrada", direct=True, dir=str(base), mins=60, account=a["id"])
    profiles = dict(accounts=[a], cams=[cam], interval=37, consent="yes")
    lib.atomic(base / "profiles.json", profiles)
    lib.atomic(base / "appearance.json", dict(dark=True))
    local = base / "video.mp4"
    local.write_bytes(bytes(32))
    csv = base / "video.csv"
    csv.write_bytes(bytes(32))
    job = Backup(base)
    job.db.execute(
        "insert into video values(?,?,?,?,?,?,?,?)",
        (
            key("test"),
            "2026-12-25 12:05:00",
            "2026-12-25 13:05:00",
            60,
            local.name,
            sha(local),
            sha(csv),
            1,
        ),
    )
    job.db.commit()
    stem = a["id"] + "/Entrada_bbbbbbbb/2026-12-25/120500_60min_" + key("test")[:16]
    fs = [
        dict(path=stem + ext, size=32, rid=ext, modified="date", hashes={})
        for ext in [".mp4", ".csv"]
    ]
    index = lib.folder(base, a) / "index.json"
    lib.atomic(
        index,
        dict(
            entries=[dict(files=fs, mins=60, name="Entrada", b="2026-12-25 12:05:00", moves=0)],
            app=64,
        ),
    )
    items = candidates(base, a)
    remote = Fake(a, fs)

    # Build the data block of the test.
    def block(selection):
        try:
            remove(base, remote, selection, [cam], print)
        except ValueError:
            return
        raise AssertionError()

    block(items)
    job.db.execute("update video set protected=0")
    job.db.commit()
    job.db.close()
    block(items * 2)
    block([dict(items[0], aid="c" * 32)])
    wrong = deepcopy(items)
    wrong[0]["entry"]["files"][0]["path"] = "../otro.mp4"
    block(wrong)
    remote.objects[stem + ".csv"]["ID"] = "foreign"
    block(items)
    assert not remote.calls
    remote.objects[stem + ".csv"]["ID"] = ".csv"
    remote.objects["other.mp4"] = {"Size": 32}
    assert remove(base, remote, items, [cam], print) == 1
    assert list(remote.objects) == ["other.mp4"] and not candidates(base, a)
    assert reconcile(base, a, [cam], remote, preview=True) == (0, 0)
    config = base / (a["id"] + ".conf")
    config.write_bytes(b"demo")
    disable = Mock()
    forget = Mock()
    prefs = reset(base, profiles, False, disable, forget)
    assert (
        prefs["accounts"] == [a]
        and prefs["interval"] == 10
        and config.exists()
        and not forget.called
    )
    assert not reset(base, profiles, True, disable, forget)["accounts"] and not config.exists()
    forget.assert_called_once_with("TrisBackup4/" + cam["id"])
    assert local.exists() and csv.exists() and disable.call_count == 2


if __name__ == "__main__":
    for provider in ("drive", "onedrive"):
        with TemporaryDirectory() as folder:
            run(Path(folder).resolve(), provider)
    print("OK perfiles, conservación, selección y exclusiones")
