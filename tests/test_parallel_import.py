# Exercise parallel import behavior in an isolated test environment.
import hashlib
import json
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime as D
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from trisbackup.backup import exports as exports_module
from trisbackup.backup import parallel_import as parallel_import_module
from trisbackup.backup import provenance as provenance_module
from trisbackup.cameras import access as access_module
from trisbackup.system import history as history_module
from trisbackup.ui import imports as imports_module

with tempfile.TemporaryDirectory() as t:
    root = Path(t)
    p = root / "index.csv"
    for origins, expect in [
        (["Red local", "Sin registro"], "Origen parcial"),
        (["Sin registro"], "Sin registro"),
        (["Red local", "VMS"], "Mixto"),
        (["Red local", "VMS", "Sin registro"], "Mixto"),
        (["VMS", "Sin registro"], "Origen parcial"),
    ]:
        p.write_text("Origen\n" + "\n".join(origins), encoding="utf8")
        assert provenance_module.from_csv(p) == expect
    store = history_module.Store(root)
    item = dict(camera="A", account="B", path="index.csv", size=p.stat().st_size, source46="Mixto")
    store.put("a", item, "Verificado")
    db = sqlite3.connect(root / "cloud.sqlite")
    db.execute("create table catalog(data,code,account)")
    db.execute(
        "insert into catalog(data) values(?)",
        (
            json.dumps(
                dict(
                    source46="Mixto",
                    files=[
                        dict(item, local=str(p), sha=hashlib.sha256(p.read_bytes()).hexdigest())
                    ],
                )
            ),
        ),
    )
    db.commit()
    db.close()
    assert history_module.Store(root).rows(origins=True)[0][-1] == "Origen parcial"
    assert imports_module.covered([(0, 5), (5, 10)], 3, 8)
    assert not imports_module.covered([(0, 4), (5, 10)], 3, 8)
    assert exports_module.watch([dict(link41=access_module.BOTH)]) is not None
    raw = root / "sample"
    raw.write_bytes(b"abc")
    b = D(2026, 1, 1)
    e = D(2026, 1, 1, 0, 5)
    rec = (raw, b, e, 0, 3, raw.stat().st_mtime_ns)
    db = sqlite3.connect(":memory:")
    db.executescript(
        "create table source(b,e);create table state(k,v);insert into state values('device','test');"
    )
    j = SimpleNamespace(db=db, log=print, check=lambda: None)
    with (
        patch.object(parallel_import_module, "scan", return_value=[rec]),
        ThreadPoolExecutor(1) as pool,
    ):
        proc = parallel_import_module.Parallel(
            j, dict(serial41="test", id="cam", account="ac"), root, b, e, pool, root
        )
        for name, n, queued in [("[M]a", 3, 0), ("a", 4, 0), ("abc", 3, 1)]:
            data = [dict(FileName=name, BeginTime=str(b), EndTime=str(e))]
            assert len(proc.reserve(data, {name: n}, "test")) == 1 - queued
            assert len(proc.queue) == queued
            if queued:
                assert proc.queue[0][2].result().read_bytes() == b"abc"
    db.close()
print("OK origen, historial, panel y prioridad SD")
