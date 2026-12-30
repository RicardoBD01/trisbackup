# Exercise repair behavior in an isolated test environment.
import tempfile
from pathlib import Path

from trisbackup.backup.engine import Backup, key, sha
from trisbackup.cloud.accounts import CloudAccount, gather, reconcile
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
    job = Backup(base)
    p = base / "uno.mp4"
    p.write_bytes(bytes(range(256)) * 4)
    idx = p.with_suffix(".csv")
    idx.write_text("prueba")
    job.db.execute(
        "insert into video values(?,?,?,?,?,?,?,?)",
        (key("uno"), "2026-12-25 12:05:00", "2026-12-25 13:05:00", 60, p.name, sha(p), sha(idx), 0),
    )
    job.db.commit()
    job.db.close()
    cam = dict(id="demo", name="demo", dir=str(base), mins=60)
    (x,) = gather([cam])[0].values()
    for provider, n in [("onedrive", 0), ("drive", 109)]:
        a = dict(id=provider, provider=provider, days=0, gb=0, alias=provider)
        r = Local(base, a, rc)
        r.call("config", "create", "cuenta", "local", "--no-output")
        target = base / provider
        r.remote = "cuenta:" + target.as_posix()

        # Synchronizes the fragments of the requested interval.
        def sync(preview=False):
            return reconcile(base, a, [cam], r, lambda x: None, preview, False)

        bad = target / x["files"][0]["path"]
        bad.parent.mkdir(parents=True)
        bad.write_bytes(b"")

        # explain why an operation isn 't allowed.
        def blocked():
            try:
                sync()
                raise AssertionError()
            except ValueError as ex:
                print("Bloqueado", str(ex)[:35])

        blocked()
        assert bad.read_bytes() == b""
        bad.unlink()
        original = r.upload

        # Searches and communicates the case to the complainant.
        def fail(p, k):
            bad.write_bytes(b"X" * 55)
            raise InterruptedError()

        r.upload = fail
        try:
            sync()
            raise AssertionError()
        except InterruptedError:
            pass
        r.upload = original
        blocked()
        assert bad.read_bytes() == b"X" * 55
        bad.write_bytes(p.read_bytes()[:n])
        assert sync(True) == (2, 0) and bad.stat().st_size == n

        # Reforms recovery for a single item.
        def isolated():
            return reconcile(
                base,
                a,
                [cam],
                r,
                lambda x: None,
                False,
                False,
                defer=True,
                only=cam["id"] + "/" + key("uno"),
            )

        # Simulates an interruption just after uploading the file.
        def cut_after_upload(p, k):
            original(p, k)
            raise InterruptedError()

        r.upload = cut_after_upload
        try:
            isolated()
            raise AssertionError()
        except InterruptedError:
            pass
        r.upload = original
        assert isolated() == (0, 0) and sync() == (0, 0)
        assert len(r.inventory()) == 2 and sha(bad) == sha(p)
        bad.write_bytes(b"")
        blocked()
        assert bad.stat().st_size == 0
        print(provider, n, "OK")
