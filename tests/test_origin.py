# Exercise origin behavior in an isolated test environment.

import hashlib
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from trisbackup.cloud.origin import cachekey, fetch

accounts = [dict(id=str(n), provider=p, alias="demo") for n, p in enumerate(("drive", "onedrive"))]
view = SimpleNamespace(accounts=accounts, base=None, rc=None)


# Keeping track of the result of the operation.
def record(n):
    files = [
        dict(
            path="demo/2026-12-24/archivo." + k,
            size=3,
            sha=hashlib.sha256(b"abc").hexdigest(),
            rid=n + k,
        )
        for k in ("mp4", "csv")
    ]
    return dict(aid=n, ob=dict(size=6, files=files))


log = []


# Simulates the service that's replaced by the test.
class Dummy:
    # Initialize this object's state and dependencies.
    def __init__(self, base, a, rc, stop):
        self.remote = a["id"]

    # Check the metadata from a destination file.
    def stat(self, path):
        return dict(ID=self.remote + path[-3:], Size=3)

    # Run the account command with your settings.
    def call(self, op, path, dest, flag):
        assert op == "copyto" and path.startswith(self.remote + "/") and flag == "--immutable"
        log.append((self.remote, op))
        dest.write_bytes(b"abc")


with tempfile.TemporaryDirectory() as tmp, patch("trisbackup.cloud.origin.CloudAccount", Dummy):
    a, b = record("0"), record("1")
    assert cachekey(a) != cachekey(b)
    assert fetch(view, a, tmp, None) != fetch(view, b, tmp, None)
    assert log == [("0", "copyto")] * 2 + [("1", "copyto")] * 2
    a["aid"] = "1"
    try:
        fetch(view, a, tmp, None)
        raise AssertionError()
    except ValueError:
        pass
    assert len(log) == 4
    a["aid"] = "0"
    a["ob"]["files"][1]["sha"] = "0" * 64
    try:
        fetch(view, a, tmp, None)
        raise AssertionError()
    except ValueError:
        pass
    print("Separación de cuentas, identidad y rechazo de huella incorrecta OK")
