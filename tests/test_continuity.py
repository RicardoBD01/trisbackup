# Exercise continuity behavior in an isolated test environment.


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
from trisbackup.playback import timeline
from trisbackup.playback.player import Viewer


# Check your chosen settings before saving them.
def test(base):
    d = D(2026, 12, 31, 23, 59, 58)
    clips = []
    for i in range(2):
        path = base / (str(i) + ".mp4")
        subprocess.run(
            [
                multimedia_module.FF,
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc=size=160x90:rate=12:duration=2",
                "-vcodec",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(path),
            ],
            check=True,
            creationflags=0x08000000,
        )
        b = d + T(seconds=2 * i)
        e = b + T(seconds=2)
        path.with_suffix(".csv").write_text(
            f"Desde cámara,Hasta cámara,Inicio MP4 (s),Fin MP4 (s),Tipo\n{b},{e},0,2,Movimiento\n",
            encoding="utf8",
        )
        clips.append(
            dict(p=path, b=b, e=e, aid="demo", name="Banco", ob=None, origin="Disco local")
        )
    assert timeline.adjacent(clips, clips[0]) is clips[1]
    for change in (
        dict(aid="otro"),
        dict(name="otro"),
        dict(b=d + T(seconds=3)),
        dict(origin="otra"),
    ):
        assert timeline.adjacent([clips[0], dict(clips[1], **change)], clips[0]) is None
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
            moves=1,
        )
    with patch("trisbackup.cloud.catalog.records", return_value=clips):
        a = Viewer(view)
        a.cache.update({source_labels.cachekey(x): x["p"] for x in clips})
        book.select(a.home.page)

        # Starts operation of the continuity test.
        def start():
            a.skip_tab = True
            book.select(a.page)
            a.only.set(False)
            a.choose(d.date(), 86398, True)

        checks = []

        # Watch for changes that require an update of the continuity test.
        def watch():
            if (
                a.pic
                and a.playing
                and a.current["p"] == clips[1]["p"]
                and a.day.year == 2027
                and a.pos > 0.2
            ):
                checks.append((a.day, a.pos, a.only.get()))
                assert a.day == D(2027, 1, 1).date() and a.pos < 2
                if len(checks) == 1:
                    a.only.set(True)
                    a.choose(d.date(), 86398, True)
                else:
                    app.quit()
                    return
            app.after(32, watch)

        app.after(700, start)
        app.after(750, watch)
        app.after(14500, app.quit)
        app.mainloop()
        print(a.day, a.pos, a.msg.cget("text"))
        a.close()
        app.destroy()
        time.sleep(1)
        print(checks, errors)
        assert not errors and len(checks) == 2


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        test(Path(folder))
