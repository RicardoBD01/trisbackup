# Exercise authorization behavior in an isolated test environment.
import json
import tempfile
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

from trisbackup.cloud import authorization as a

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    ac = dict(id="a" * 32, provider="onedrive", alias="Demo")

    # Simulates the service that's replaced by the test.
    class Mock:
        # Initialize this object's state and dependencies.
        def __init__(self, p, ac, rc=None, stop=lambda: False):
            self.conf = p / (ac["id"] + ".conf")
            self.ac = ac
            self.stop = stop
            self.rc = rc

        # Run the account command with your settings.
        def call(self, *cmd):
            if cmd[0] == "about":
                return "{}"
            if cmd[1] == "delete":
                assert self.conf.parent != base
                return ""
            return json.dumps(dict(**{"cuenta": json.loads(self.conf.read_text())}))

        # Complete the matching of the selected account.
        def link(self):
            self.conf.write_text(
                json.dumps(
                    dict(
                        type="onedrive",
                        token=json.dumps(dict(access_token="secret", refresh_token="private-new")),
                        drive_id=unit,
                    )
                )
            )

    r = Mock(base, ac)
    r.conf.with_suffix(".dpapi").touch()
    r.conf.write_text(
        json.dumps(
            dict(
                type="onedrive",
                drive_id="orig",
                token=json.dumps(
                    dict(
                        access_token="secret",
                        refresh_token="private",
                        expiry=(a.now() + a.timedelta(minutes=30)).isoformat(),
                    )
                ),
            )
        )
    )
    initial = r.conf.read_bytes()
    info = a.status(r, True)
    assert (
        a.summary(info) == "Verificado"
        and a.summary(info, a.now() + a.timedelta(hours=1)) == "Por renovar"
    )
    assert a.summary(dict(info, mode="Prueba"), a.now() + a.timedelta(days=7)) == "Revisar prueba"
    assert "private" not in a.path(base, ac).read_text() and "secret" not in str(info)
    with patch.object(r, "call", side_effect=PermissionError()):
        assert a.summary(a.status(r)) == "Reautorizar"
    with patch.object(a, "CloudAccount", Mock):
        unit = "other"
        try:
            a.renew(r)
        except ValueError:
            pass
        else:
            raise AssertionError()
        assert r.conf.read_bytes() == initial
        unit = "orig"
        assert a.renew(r)["renew"] and r.conf.read_bytes() != initial
    root = tk.Tk()
    root.withdraw()
    w = a.dialog(root, base, dict(ac, **{"propio": True}), None, None, lambda: False, lambda: None)
    root.update()
    w.destroy()
    root.destroy()
    print("OK")

    # Google's renewal with the same path but different remote identifier.
    ac.update(provider="drive", **{"propio": True})
    r.conf.with_suffix(".oauth").touch()
    r.conf.write_text(
        json.dumps(
            dict(type="drive", scope="drive.file", token=json.dumps(dict(refresh_token="private")))
        )
    )
    initial = r.conf.read_bytes()
    a.atomic(
        a.folder(base, ac) / "index.json",
        dict(entries=[dict(files=[dict(path=ac["id"] + "/clip.mp4", rid="correct")])]),
    )

    # Simulates the service that's replaced by the test.
    class Drive(Mock):
        # Complete the matching of the selected account.
        def link(self):
            self.conf.write_text(
                json.dumps(
                    dict(
                        type="drive",
                        scope="drive.file",
                        token=json.dumps(dict(access_token="secret", refresh_token="new")),
                    )
                )
            )

        # Check the metadata from a destination file.
        def stat(self, k):
            return dict(ID=rid)

    with patch.object(a, "CloudAccount", Drive):
        rid = "wrong"
        try:
            a.renew(r)
        except ValueError:
            pass
        else:
            raise AssertionError()
        assert initial == r.conf.read_bytes()
        rid = "correct"
        assert a.renew(r)["renew"] and initial != r.conf.read_bytes()
    print("Drive OK")
