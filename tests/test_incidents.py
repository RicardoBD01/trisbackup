# Exercise incidents behavior in an isolated test environment.

import contextlib
import tempfile
import threading
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path
from unittest.mock import patch

from trisbackup.backup import cycle
from trisbackup.backup import incidents as inc
from trisbackup.backup.engine import Backup, key
from trisbackup.ui import incidents as incident_panel


# Displays the next step of animation.
def frame(s):
    bits = (
        ((s.year - 2000) << 26)
        | (s.month << 22)
        | (s.day << 17)
        | (s.hour << 12)
        | (s.minute << 6)
        | s.second
    )
    return bytes([0, 0, 1, 252, 3, 1, 0, 0]) + bits.to_bytes(4, "little") + bytes([1, 0, 0, 0, 10])


b = D(2026, 12, 28, 20)
raw = b"".join(frame(b + T(seconds=i)) for i in [0, 1, 5, 6])
parts, detail = inc.recover(raw + bytes([0, 0, 1, 253, 7, 0, 0, 0, 1]), b, b + T(seconds=7), None)
assert len(parts) == 2 and parts[0][1] == b + T(seconds=2) and parts[1][0] == b + T(seconds=5)
assert "faltan 6" in detail
for bad in (b"", b"xxx", b"\0\0\1", frame(b - T(minutes=1)), frame(b) + frame(b - T(seconds=2))):
    try:
        inc.recover(bad, b, b + T(minutes=1), None)
    except ValueError:
        continue
    raise AssertionError("Se aceptaron datos sin origen fiable")
with tempfile.TemporaryDirectory() as work:
    j = Backup(work, log=lambda s: None)
    with contextlib.closing(j.db):
        # Incorporates an item into an incident test record.
        def add(i, data):
            t = b + T(seconds=i)
            j.add(key(str(i)), t, t + T(seconds=1), False, len(data), lambda p: p.write_bytes(data))

        add(0, frame(b))
        add(1, b"xx")
        add(2, frame(b + T(seconds=2)))
        rows = list(j.db.execute("select * from source order by b"))
        assert inc.prepare(j, rows, None) == [rows[0], rows[2]]
        assert len(list(j.groups(inc.prepare(j, rows, None)))) == 2
        assert (
            incident_panel.snapshot(Path(work), dict(dir=work, mins=60))[1][0][4] == "En cuarentena"
        )
        assert (j.raw / (key("1") + ".h26x")).read_bytes() == b"xx"
        inc.retry(work, key("1"))
        assert inc.prepare(j, rows, None) == [rows[0], rows[2]]
        j.cloud51 = [(b, b + T(seconds=1))]
        assert inc.overlap(j, b, b + T(seconds=1)) and not inc.overlap(
            j, b + T(seconds=1), b + T(seconds=2)
        )
        with patch.object(j, "export", side_effect=RuntimeError("invalid data")):
            assert not j.checked_export51([(b, b + T(seconds=1), 0, rows[0], [])])
        with patch.object(
            j, "export", side_effect=ValueError("Espacio insuficiente para convertir")
        ):
            try:
                j.checked_export51([(b, b + T(seconds=1), 0, rows[0], [])])
            except ValueError:
                pass
            else:
                raise AssertionError("Se ocultó un fallo de disco")
    wake = threading.Event()
    wake.set()
    messages = []
    cycle.wait_pending(
        Path(work),
        None,
        [],
        threading.Event(),
        messages.append,
        None,
        False,
        600,
        None,
        wake51=wake,
    )
    assert not wake.is_set() and "recuperada" in messages[0]
print("OK 51")
