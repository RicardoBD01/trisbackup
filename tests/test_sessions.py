# Exercise sessions behavior in an isolated test environment.
import tempfile
from pathlib import Path
from types import SimpleNamespace

from trisbackup.backup.engine import sha
from trisbackup.cloud.sessions import Expired, Transient, Upload, parse_offset, persist


# Check how a transfer defect is reported.
def verify_error(fn, exc):
    try:
        fn()
    except exc:
        return
    raise AssertionError("No se detectó el error previsto.")


assert parse_offset(True, 308, {"range": "bytes=0-42"}, {}, 99) == 43
assert parse_offset(False, 200, {}, dict(nextExpectedRanges=["43-"]), 99) == 43
assert parse_offset(True, 308, {}, {}, 99) == 0
verify_error(
    lambda: parse_offset(False, 200, {}, dict(nextExpectedRanges=["1-3", "6-"]), 9), ValueError
)
verify_error(lambda: parse_offset(True, 404, {}, {}, 9), Expired)
verify_error(lambda: parse_offset(False, 410, {}, {}, 9), Expired)
with tempfile.TemporaryDirectory() as d:
    base = Path(d)
    p = base / "a.mp4"
    p.write_bytes(bytes(range(100)))
    f = dict(local=str(p), size=100, path="ruta/a.mp4", sha=sha(p))
    for provider in ["drive", "onedrive"]:
        remote = SimpleNamespace(
            conf=base / "a.conf",
            ac={"id": provider, "provider": provider},
            remote="cuenta:TrisBackup/" + provider,
            stop=lambda: False,
            meter=lambda n: None,
            inventory=lambda: {},
        )
        u = Upload(remote, f, None, print)
        state = dict(
            url="https://unused.invalid/secret",
            sha=f["sha"],
            size=100,
            path=u.full,
            offset=0,
            provider=provider,
            rid=None,
        )
        persist(u.file, state)
        assert b"unused.invalid" not in u.file.read_bytes()
        offsets = iter([43, 72])
        u.offset = lambda: next(offsets)
        u.wait = lambda n: None
        calls = []

        # Sends the request for a session test and controls the response.
        def send(url, method, body, headers):
            calls.append(headers["Content-Range"])
            if len(calls) == 1:
                raise Transient()
            return 200, {}, dict(id="ok", size=100)

        u.request = send
        u.run()
        assert calls == ["bytes 43-99/100", "bytes 72-99/100"]

        # Simulates the expiry of the meeting.
        def expired():
            raise Expired()

        u.offset = expired
        u.create = lambda: None
        assert u.start() == 0
        remote.inventory = lambda: {f["path"]: {"ID": "other"}}
        verify_error(u.start, ValueError)
        state.update(sha="changed")
        persist(u.file, state)
        verify_error(u.start, ValueError)
    print("Offsets, sesión cifrada, acuse perdido, caducidad y conflictos OK")
