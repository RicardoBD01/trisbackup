# Exercise diagnostics behavior in an isolated test environment.

import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path
from types import SimpleNamespace

from trisbackup.system import history as h
from trisbackup.ui import diagnostics as s

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    store = h.Store(base)
    with closing(sqlite3.connect(store.path)) as cx, cx:
        for n in list(range(50, 0, -1)) + [51, 0]:
            cx.execute(
                "insert into uploads values(?,?,?,?,?,?,?)",
                (
                    str(n),
                    f"2026-12-28 20:{n:02}:00" if n else "Anterior",
                    "A",
                    "B",
                    str(n) + ".csv",
                    n,
                    "Verificado",
                ),
            )
    values = [r[0] for i in (0, 20, 40) for r in store.rows(i, ids=True, limit=20)]
    assert values == [str(i) for i in range(51, -1, -1)]
    assert store.rows(0, "Hora", False, True)[-1][0] == "0"
    assert store.rows(0, "MB", False, True)[0][0] == "0"
    e = ("2026-12-28 21:00:00", "Error", "ERROR · DemoCam · Cámara sin conexión")
    q = {"DemoCam": []}
    assert s.state(e, set(), [], q)[0] == s.ACTION
    assert s.state(e, set(), [("2026-12-28 22:00:00", "Patio → otra")], q)[0] == s.ACTION
    assert s.state(e, set(), [("2026-12-28 22:00:00", "DemoCam → nube")], q)[0] == s.DONE
    s.toggle(base, e)
    assert s.state(e, s.marked(base), [], q)[0] == s.DONE
    s.toggle(base, e)
    assert not s.marked(base)
    b = D(2026, 12, 28, 23, 40)
    end = b + T(minutes=20)
    assert s.explain(dict(b=b, e=end, mins=60)) == "Cambio de día"
    assert "no registrada" in s.explain(dict(b=b, e=b + T(minutes=5), mins=60))
    j = SimpleNamespace(minutes=60, only31=[1])
    assert s.reason(j, b, end, False) == "Cambio de día"
    assert s.reason(j, b, b + T(minutes=10), False) == "Fin de la tanda seleccionada"
    assert "Recuperación" in s.reason(j, b, end, True)
    assert not s.reason(j, b, b + T(minutes=60), False)
    j.size31 = 100
    assert "tamaño" in s.reason(j, b, end, False)
print("OK 52")
