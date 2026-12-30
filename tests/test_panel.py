# Exercise panel behavior in an isolated test environment.
import tempfile
from pathlib import Path

from trisbackup.ui.panel import lines, record, scan

with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    a = dict(id="a", alias="demo")
    c = dict(id="c", dir=str(root), name="Patio", account="a", mins=60)
    assert scan(root, [c], [a])[0][0][4] == 0
    record(root, {"inicio": "2026-12-25 12:00", "errors": []})
    record(root, {"inicio": "2026-12-25 13:00", "errors": ["Sin conexión"]})
    assert len(list(lines(root / "cycles.jsonl"))) == 2
    print("Historial, errores y perfil vacío OK")
