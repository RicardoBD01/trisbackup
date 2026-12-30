# Exercise center behavior in an isolated test environment.

import tempfile
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace as NS
from unittest.mock import patch

import win32crypt

from trisbackup.cloud.catalog import read
from trisbackup.notifications.center import Center, space_event
from trisbackup.playback.reading import Changed, Limited, Reader
from trisbackup.ui.navigation import listing


# Executs the operation of the centre test and communicates its result.
def run():
    with patch("trisbackup.notifications.center.source_labels.label", return_value="Demo"):
        assert not space_event({"gb": 10}, {"free": 20, "total": 100}, 10)
        assert space_event({"gb": 10}, {"free": 8, "total": 100}, 10)
        assert space_event({"gb": 10}, {"app": 9.5e9}, 10)
    r = Reader(
        NS(
            meta={"hashes": {"md5": "x"}, "rid": "demo"},
            remote=NS(ac={"provider": "drive"}),
            host=NS(stop=threading.Event()),
        )
    )
    with (
        patch("trisbackup.playback.reading.http.client.HTTPSConnection") as https,
        patch.object(r, "token", return_value="x"),
    ):
        response = https.return_value.getresponse.return_value
        response.getheader.return_value = "3"
        for status, reason, exc in [
            (403, b"userRateLimitExceeded", Limited),
            (408, b"", Limited),
            (429, b"", Limited),
            (403, b"downloadQuotaExceeded", Changed),
            (403, b"permission", Changed),
        ]:
            response.status = status
            response.read.return_value = reason
            try:
                r.get()
                raise AssertionError()
            except exc as err:
                if exc is Limited:
                    assert err.delay == 3
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        app = tk.Tk()
        from trisbackup.ui import components as components_module

        components_module.layout(app)
        app.withdraw()
        sty = ttk.Style()
        sty.theme_use("clam")
        items = [
            dict(b=datetime(2026, 12, 24), name="Entrada", origin=s, ob=True)
            for s in ["Drive", "OneDrive"]
        ]
        view = NS(view=NS(accounts=[], base=root), library=items, paint=lambda: None, playing=False)
        c = Center(app, tk.Frame(app), sty, view, root)
        c.save34("Oscuro", "Violeta", 20)
        assert read(c.file) == dict(theme="Oscuro", dark=True, accent="Violeta", limit=20)
        c.add("Error", "Prueba")
        c.add("Error", "Prueba")
        c.open()
        assert len(c.body50.winfo_children()) == 1 and c.unread == 0
        c.filter.set("Espacio")
        c.render()
        assert c.body50.winfo_children()[0].cget("text").startswith("Sin avisos")
        c.win.destroy()
        calls = []

        # Gets a miniature from the video.
        def shot(v, auto):
            k = v["origin"]
            calls.append(k)
            (root / "thumbnails").mkdir(exist_ok=True)
            (root / "thumbnails" / (k + ".bin")).write_bytes(
                win32crypt.CryptProtectData(bytes(256 * 144 * 3), None, k.encode(), None, None, 1)
            )

        home = NS(
            page=app,
            viewer=view,
            base=root,
            shots=set(),
            running=False,
            uid=lambda x: x["origin"],
            shot=shot,
        )
        win, tree, q = listing(home)
        p = tree.preview
        p.select("0")
        p.select("1")
        limit = time.monotonic() + 2
        while time.monotonic() < limit and not p.photo:
            app.update()
            time.sleep(0.02)
        assert calls == ["OneDrive"] and p.photo.width() == 256 and p.canvas.winfo_height() > 100
        q.set("xyz")
        app.update()
        assert not tree.get_children() and not p.photo
        win.destroy()
        app.destroy()
    print("OK avisos, preferencias, miniaturas y errores de Google Drive")


if __name__ == "__main__":
    run()
