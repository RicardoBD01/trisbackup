# Exercise sorting behavior in an isolated test environment.
import hashlib
import json
import sqlite3
import tkinter as tk
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from tkinter import ttk

from trisbackup.backup.coverage import pending_notice
from trisbackup.ui.panel import complete38, counts38
from trisbackup.ui.tables import Table, key
from trisbackup.ui.uploads import Uploads

assert key("275 B") < key("1,7 KB") < key("11.99 MB") < key("1 GB")
assert key("31/12/2025") < key("01/01/2026") and key("2:30:00") < key("10:00:00")
assert key("Cámara 2") < key("Camara 10") and key("192.168.9.9") < key("192.168.9.100")
with TemporaryDirectory() as td:
    d = Path(td)
    rows = [[i, i + 1] for i in range(5)]
    (d / "pending-legacy-a.txt").write_text(hashlib.sha256(json.dumps(rows).encode()).hexdigest())
    assert not pending_notice(d, "a", rows)
    assert not pending_notice(d, "a", rows[1:])
    assert not pending_notice(d, "a", rows[1:])
    assert pending_notice(d, "a", rows)
    assert pending_notice(d, "b", rows)
    assert not pending_notice(d, "a", []) and pending_notice(d, "a", rows[:1])

    # Convert a camera record to local structure.
    def entry(root):
        return dict(
            files=[
                dict(path="a." + ext, local=root + "/file." + ext, rid="id")
                for ext in ("mp4", "csv")
            ]
        )

    assert complete38(entry("a")) and not complete38(dict(files=[]))
    assert counts38(
        {"c/1": entry("a"), "c/2": entry("a/Batches/t"), "c/3": entry("z"), "e/1": entry("x")},
        {"id": "c"},
        {"c/1"},
    ) == (1, 1, 1, 3)
    app = tk.Tk()
    app.withdraw()

    # Execut the action associated with the pressurized position.
    def click(t, k):
        t.tk.call(t.heading(k, "command"))
        app.update()

    t = Table(app, columns=(0, 1), show="headings")
    t.heading(0, text="Cuenta")
    t.heading(1, text="Fecha")
    t.insert("", "end", iid="A", values=("Cámara 2", "31/12/2026"))
    t.insert("", "end", iid="B", values=("Cámara 10", "01/01/2026"))
    t.selection_set("A")
    click(t, 1)
    assert t.get_children() == ("B", "A") and t.selection() == ("A",)
    click(t, 1)
    assert t.get_children() == ("A", "B")
    t.insert("", "end", iid="C", values=("Cámara 3", "20/12/2026"))
    app.update()
    assert t.get_children() == ("A", "C", "B")
    click(t, 0)
    click(t, 0)
    assert t.get_children() == ("B", "C", "A")
    b = ttk.Notebook(app)
    for i in range(3):
        b.add(ttk.Frame(b))
    u = Uploads(b, d)
    with closing(sqlite3.connect(u.store.path)) as cx, cx:
        cx.executemany(
            "INSERT INTO uploads VALUES(?,?,?,?,?,?,?)",
            [
                (
                    str(i),
                    "2026-12-27 03:30:00",
                    "Entrada",
                    "Nube",
                    "a/video" + str(i) + ".mp4",
                    275 + i * 100000,
                    "Verificado",
                )
                for i in range(407)
            ],
        )
    u.reload(0)
    click(u.tree, "MB")
    assert u.tree.get_children()[0] == "0"
    u.reload(400)
    assert len(u.tree.get_children()) == 7
    click(u.tree, "MB")
    assert u.tree.get_children()[0] == "406"
    click(u.tree, "Archivo")
    assert u.tree.get_children()[2] == "2"
    u.file(dict(camera="Entrada", account="Nube", path="z/zzz.mp4", size=19000000))
    click(u.tree, "Estado")
    click(u.tree, "Archivo")
    u.file(dict(checking=True))
    u.file(dict(verified=True))
    u.finish("OK")
    assert u.row is None
    app.destroy()
print("OK 38")
