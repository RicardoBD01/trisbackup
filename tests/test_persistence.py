# Exercise persistence behavior in an isolated test environment.
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from tkinter import Tk, ttk

from trisbackup.ui.tables import Table
from trisbackup.ui.uploads import Uploads


# Check the necessary conditions for the persistence test.
def check(base, stage):
    root = Tk()
    root.withdraw()
    root.sortfile39 = base / "sorting.json"
    b = ttk.Notebook(root)
    for i in range(3):
        b.add(ttk.Frame(b))
    u = Uploads(b, base)
    t = Table(root, columns=(0, 1), show="headings")
    t.heading(0, text="Nombre")
    t.heading(1, text="Fecha")
    t.insert("", "end", iid="a", values=("Dos", "22/12/2026"))
    t.insert("", "end", iid="b", values=("Uno", "13/03/2026"))

    # Execut the action associated with the pressurized position.
    def click(w, k):
        w.tk.call(w.heading(k, "command"))
        root.update()

    root.update()
    if stage == "start":
        with closing(sqlite3.connect(u.store.path)) as cx, cx:
            cx.executemany(
                "INSERT INTO uploads VALUES(?,?,?,?,?,?,?)",
                [
                    (
                        str(i),
                        "2026-12-27 03:30:00" if i < 403 else "Anterior",
                        "DemoCam",
                        "Nube",
                        "a/video" + str(i) + ".mp4",
                        275 + i,
                        "Verificado",
                    )
                    for i in range(407)
                ],
            )
            cx.execute("UPDATE uploads SET at='2025-01-01 00:00:01' WHERE id='0'")
            cx.execute("UPDATE uploads SET at='2026-12-28 00:00:01' WHERE id='1'")
        click(t, 1)
        click(u.tree, "Hora")
        assert u.tree.get_children()[0] == "0"
        u.reload(400)
        assert list(u.tree.get_children())[-4:] == ["406", "405", "404", "403"]
        click(u.tree, "Hora")
    else:
        assert "▼" in u.tree.heading("Hora", "text") and "▲" in t.heading(1, "text")
    assert u.tree.get_children()[0] == "1" and t.get_children() == ("b", "a")
    u.reload(400)
    assert list(u.tree.get_children())[-4:] == ["406", "405", "404", "403"]
    root.destroy()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        check(Path(sys.argv[1]), sys.argv[2])
    else:
        with tempfile.TemporaryDirectory() as temp:
            for stage in ["start", "restart"]:
                subprocess.run(
                    [sys.executable, "-m", "tests.test_persistence", temp, stage], check=True
                )
        print("OK 39")
