# Exercise forms behavior in an isolated test environment.
import datetime
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from trisbackup.ui import forms as u

with tempfile.TemporaryDirectory() as d:
    base = Path(d)
    a = {"id": "1" * 32}
    b = {"id": "2" * 32}
    data = dict(
        accounts=[a, b],
        cams=[dict(account=a["id"], name="C1"), dict(account=b["id"], name="C2")],
        consent="yes",
    )
    imgs = base / "clip.mp4"
    imgs.write_bytes(b"preserve")
    for ac in [a, b]:
        for suffix in [".conf", ".dpapi", ".oauth", ".access.json"]:
            (base / (ac["id"] + suffix)).write_bytes(b"test")
    with patch.object(u, "atomic", side_effect=OSError):
        try:
            u.unlink(base, data, a)
        except OSError:
            pass
        else:
            raise AssertionError()
    assert len(data["accounts"]) == 2 and len(list(base.glob("1*"))) == 4
    u.unlink(base, data, a)
    assert not list(base.glob("1*")) and len(list(base.glob("2*"))) == 4
    assert (
        data["accounts"] == [b] and data["cams"][0]["detached"] and not data["cams"][0]["account"]
    )
    assert data["cams"][1] == dict(account=b["id"], name="C2") and not data["consent"]
    assert (
        imgs.read_bytes() == b"preserve"
        and json.loads((base / "profiles.json").read_text()) == data
    )
with patch("trisbackup.cameras.dvr_client.DVRIPCam") as camera:
    c = camera.return_value
    c.login.return_value = False
    assert not u.verify("192.168.1.10", "test", "fictional")
    c.login.assert_called_once()
    c.close.assert_called_once()
    c.login.return_value = True
    assert u.verify("192.168.1.10", "test", "fictional")
    assert c.login.call_count == 2
assert abs((datetime.datetime.now() - datetime.datetime.fromisoformat(u.now())).total_seconds()) < 2
print("OK")
