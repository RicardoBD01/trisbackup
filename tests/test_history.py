# Exercise history behavior in an isolated test environment.
import contextlib
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from trisbackup.system.history import Store

with TemporaryDirectory() as tmp:
    s = Store(Path(tmp))
    item = dict(camera="Entrada", account="A", path="Entrada/video.mp4", size=5000)
    s.put("1", item, "En pausa")
    s.put("2", dict(item, account="B"), "En pausa")
    s.put("3", item, "Subiendo")
    assert [r[-1] for r in s.rows()] == ["Subiendo", "En pausa"]
    s.put("3", None, "Verificado")
    s = Store(Path(tmp))
    assert [r[-1] for r in s.rows()] == ["Verificado", "En pausa"]
    with contextlib.closing(sqlite3.connect(s.path)) as db:
        assert db.execute("select count(*) from uploads").fetchone()[0] == 3
print("OK historial por destino sin perder intentos")
