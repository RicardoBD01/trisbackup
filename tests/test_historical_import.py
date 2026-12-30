# Exercise historical import behavior in an isolated test environment.
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime as D
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from trisbackup.backup import historical_import as historical_import_module
from trisbackup.backup import parallel_import as par
from trisbackup.cameras import access as v
from trisbackup.ui import wizard as wizard_module

c = dict(
    id="cam", account="a", link41=v.BOTH, serial41="tag", start="2026-12-27 12:00:00", past48=True
)
assert historical_import_module.enabled(c)
for kw in [dict(entire30=True), dict(only31=[1]), dict(link41=v.LOCAL), dict(past48=False)]:
    assert not historical_import_module.enabled(dict(c, **kw))
with tempfile.TemporaryDirectory() as tmp:
    p = Path(tmp)
    f = p / "clip"
    f.write_bytes(b"video")
    db = sqlite3.connect(":memory:")
    db.executescript(
        "create table source(b,e);create table state(k primary key,v);insert into state values('device','tag');"
    )
    rows = [
        (f, D(2026, 12, 27, h), D(2026, 12, 27, h, 5), 0, 5, f.stat().st_mtime_ns)
        for h in (9, 10, 11, 13)
    ]
    db.execute("insert into source values('2026-12-27 09:00:00','2026-12-27 09:03:00')")
    j = SimpleNamespace(db=db, check=lambda: None, log=print, minutes=60)
    with patch.object(par, "scan", return_value=rows), ThreadPoolExecutor(1) as pool:
        job = par.Parallel(j, c, p, D(2026, 12, 27, 12), None, pool, p)
        with patch(
            "trisbackup.backup.batches.spans",
            return_value=[(D(2026, 12, 27, 10), D(2026, 12, 27, 10, 5))],
        ):
            historical_import_module.prepare(job)
        assert (
            len(job.history) == 1
            and job.history[0][0][1].hour == 11
            and job.history[0][1].result().read_bytes() == b"video"
        )
        db.execute("update state set v='different' where k='device'")
        try:
            historical_import_module.prepare(job)
        except ValueError:
            pass
        else:
            raise AssertionError()
    db.close()
with (
    patch.object(wizard_module, "known", return_value="different"),
    patch.object(v, "binding", return_value=("cam", "test")),
):
    try:
        wizard_module.binding(dict(c, ip="192.168.1.10"), "path")
    except ValueError:
        pass
    else:
        raise AssertionError()
print("OK histórico, límites de fecha, solapamientos, identidad")
