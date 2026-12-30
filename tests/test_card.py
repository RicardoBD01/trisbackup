# Exercise card behavior in an isolated test environment.
import contextlib
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from trisbackup.backup import cycle
from trisbackup.cameras import card as card_module
from trisbackup.cloud import paths as paths_module
from trisbackup.system import history as history_module

start = datetime(2026, 12, 10, 7, 55)
end = start + timedelta(hours=30)
rows = [
    dict(
        BeginTime=str(start + timedelta(minutes=i)),
        EndTime=str(start + timedelta(minutes=i + 1)),
        FileName=str(i),
    )
    for i in range(156)
]


# Gets the requested information from the card test.
def fetch(b, e):
    return dict(
        Ret=100,
        OPFileQuery=[r for r in rows if b <= datetime.fromisoformat(r["BeginTime"]) < e][:64],
    )


assert card_module.first(fetch, end) == start
assert len({x["FileName"] for x in card_module.pages(fetch, start, end, lambda: None)}) == 156
assert (
    min(
        r["FileName"]
        for r in card_module.pages(fetch, start + timedelta(minutes=100), end, lambda: None)
    )
    == "100"
)
assert cycle.scope30(dict(start="a", entire30=True)) != "a"
assert (
    paths_module.relative(dict(name="Cámara", cloud="Patio/DemoCam", id="0123456789"))
    == "Patio/DemoCam/C_mara_01234567"
)
r = SimpleNamespace(ac={"provider": "drive"}, stat=lambda path: dict(IsDir=True, ID="demo_123"))
assert paths_module.lookup(r, dict(name="DemoCam", cloud="", id="0123456789")).endswith(
    "/folders/demo_123"
)
with TemporaryDirectory() as tmp:
    base = Path(tmp)
    s = history_module.Store(base)
    item = dict(camera="Prueba", account="Demo", path="test/a.mp4", size=812)
    s.put("a", item, "Subiendo")
    s.put("a", None, "Verificado")
    s.put("b", item, "Subiendo")
    history_module.notice(base, (history_module.now(), "Aviso", "Registro de prueba"))
    del s
    s = history_module.Store(base)
    assert [r[-1] for r in s.rows()] == ["Interrumpida", "Verificado"]
    assert list(history_module.notices(base))[0][-1] == "Registro de prueba"
    j = cycle.Backup(base)
    with contextlib.closing(j.db):
        b = start + timedelta(minutes=5)
        e = b + timedelta(minutes=5)
        with j.db:
            j.db.execute("insert into source values(?,?,?,?,?,?)", ("a", str(b), str(e), 0, "", 0))
        card_module.anchor(j, start)
        assert len(list(j.groups([("b", str(start), str(b)), ("a", str(b), str(e))]))) == 2
print("OK")
