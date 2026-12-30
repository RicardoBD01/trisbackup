# Exercise mosaic behavior in an isolated test environment.


import subprocess
import tempfile
import time
import tkinter as tk
import traceback
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import patch

from trisbackup.playback import multimedia as multimedia_module
from trisbackup.playback.player import Viewer


# Check your chosen settings before saving them.
def test(base):
    d = D(2026, 12, 31, 12, 0, 0)
    clips = []
    for i in range(4):
        path = base / (str(i) + ".mp4")
        subprocess.run(
            [
                multimedia_module.FF,
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                ["testsrc", "smptebars", "color=red", "color=blue"][i]
                + ("=" if i < 2 else ":")
                + "size=160x90:rate=12:duration=20",
                "-vcodec",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(path),
            ],
            check=True,
            creationflags=0x08000000,
        )
        b = d + T(seconds=(3 if i else 0))
        e = b + T(seconds=20)
        path.with_suffix(".csv").write_text(
            f"Desde cámara,Hasta cámara,Inicio MP4 (s),Fin MP4 (s),Tipo\n{b},{e},0,20,Movimiento\n",
            encoding="utf8",
        )
        clips.append(
            dict(p=path, b=b, e=e, aid="demo", name="Banco" + str(i), ob=None, origin="Disco local")
        )
    app = tk.Tk()
    app.withdraw()
    book = ttk.Notebook(app)
    book.pack()
    book.add(ttk.Frame(book), text="Panel")
    view = SimpleNamespace(app=app, book=book, base=base, accounts=[], rc=None)
    errors = []

    # Searches and communicates the case to the complainant.
    def fail(*args):
        errors.append(str(args[1]))
        traceback.print_exception(*args)
        app.quit()

    app.report_callback_exception = fail
    from trisbackup.cloud import origin as source_labels

    for j, x in enumerate(clips):
        x.update(
            ob=dict(files=[dict(path="test", rid=str(j), size=x["p"].stat().st_size, sha="demo")]),
            origin="Nube simulada",
            csv=x["p"].with_suffix(".csv"),
            scope="",
            group="demo/" + x["name"] + "/1",
            camera=x["name"],
            mins=1,
            moves=0,
        )
    with patch("trisbackup.cloud.catalog.records", return_value=clips):
        a = Viewer(view)
        a.cache.update({source_labels.cachekey(x): x["p"] for x in clips})
        book.select(a.home.page)

        # Starts operation of the Mosaic Test.
        def start():
            a.skip_tab = True
            book.select(a.page)
            a.only.set(False)
            a.camera.set("Banco0")
            a.select_source()
            a.second.set(
                next(k for k, vs in a.alternatives.items() if vs and vs[0]["p"] == clips[1]["p"])
            )
            a.choose(d.date(), 43204, False)
            from trisbackup.ui import navigation as navigation_module

            win, choices, apply = navigation_module.mosaic(a)
            for i, c in enumerate(choices):
                c.current(i + 1)
            apply()
            a.seek(43204, True)
            a.zoom(3600)

            # Updating your preview under your pointer.
            def hover():
                for t in (43204, 43205):
                    a.preview.hover(SimpleNamespace(x=40), at=t)

            app.after(250, hover)

        checks = []

        # Watch for changes that require an update of the mosaic test.
        def watch():
            if a.extra and a.pic and a.playing:
                assert (
                    len(a.tiles) == 3
                    and len(a.screen.find_withtag("connection")) == 4
                    and a.tiles[2].get(a.tiles[2].width() // 2, a.tiles[2].height() // 2)
                    != a.tiles[3].get(a.tiles[3].width() // 2, a.tiles[3].height() // 2)
                )
                assert (
                    a.current["p"] == clips[0]["p"]
                    and a.pair["p"] == clips[1]["p"]
                    and a.frame_skew < 0.001
                )
                if a.pos >= 43209 and not checks:
                    assert a.span == 3600 and any(k[-1] == 43206 for k in a.preview.buf), list(
                        a.preview.buf
                    )
                    a.preview.hide()
                    assert any(
                        a.pic.get(x, a.pic.height() // 2) != a.extra.get(x, a.extra.height() // 2)
                        for x in range(0, a.pic.width(), 8)
                    )
                    checks.append(a.pos)
                    a.seek(43214, True)
                elif checks and a.pos >= 43217:
                    checks.append(a.pos)
                    a.seek(43201, True)
                elif len(checks) == 2 and not a.pair:
                    app.quit()
            if len(checks) == 2 and not a.pair and a.pic and not a.extra and a.pos < 43203:
                checks.append(a.pos)
                app.quit()
                return
            app.after(34, watch)

        app.after(700, start)
        app.after(750, watch)
        app.after(19500, app.quit)
        app.mainloop()
        print(checks, errors, a.msg.cget("text"))
        a.close()
        app.destroy()
        time.sleep(1)
        assert not errors and len(checks) == 3


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        test(Path(folder))
