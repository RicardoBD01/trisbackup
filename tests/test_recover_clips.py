# Exercise recover clips behavior in an isolated test environment.

from contextlib import closing
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from trisbackup.backup import coverage as cov
from trisbackup.backup import incidents as inc
from trisbackup.backup import recover_clips as rec
from trisbackup.backup.engine import Backup, key, sha

a = bytes([0]) * 576
b = bytes([50]) * 576
assert rec.compare([a, a, a], [b], 1) == "distinto"
assert rec.compare([a, a, b], [a], 0) == "igual"
assert rec.compare([a, b, a], [b], 0) == "dudoso"
assert rec.compare([a, a, a], [bytes([8]) * 576], 1) == "dudoso"
assert cov.remaining56([(66, 98)], [(0, 78), (24, 32)]) == [(78, 98)]
assert cov.remaining56([(0, 9), (11, 14)], [(2, 4), (6, 12)]) == [(0, 2), (4, 6), (12, 14)]
assert not cov.remaining56([(2, 5)], [(0, 5)])
start = datetime(2026, 2, 1, 1)


# Prepare a tidal test mark.
def ts(t):
    return start + timedelta(seconds=t)


# Displays the next step of animation.
def frame(t, n):
    s = ts(t)
    bits = (
        ((s.year - 2000) << 26)
        | (s.month << 22)
        | (s.day << 17)
        | (s.hour << 12)
        | (s.minute << 6)
        | s.second
    )
    return bytes([0, 0, 1, 252, 3, 1, 0, 0]) + bits.to_bytes(4, "little") + bytes([1, 0, 0, 0, n])


for same in (False, True):
    with TemporaryDirectory() as d:
        j = Backup(d, log=lambda _: None)
        with closing(j.db):
            data = b"".join(frame(k, 10) for k in range(6)) + bytes([0, 0, 1, 253, 7, 0, 0, 0, 1])
            for i, (begin, end, raw) in enumerate(
                [(0, 5, data), (2, 3, frame(2, 10 if same else 90))]
            ):
                j.add(
                    key(str(i)), ts(begin), ts(end), False, len(raw), lambda p: p.write_bytes(raw)
                )
            rows = list(j.db.execute("select * from source order by b"))
            for row, reason in zip(rows, ("Archivo truncado", "Solapamiento")):
                inc.report(j, row, reason, "En cuarentena", "")
            with (
                patch.object(
                    rec, "decode", side_effect=lambda j, p: [a] * p[3] if same or p[3] > 1 else [b]
                ),
                patch.object(j, "export") as exp,
            ):
                j.cloud51 = [(ts(5), ts(7))]
                try:
                    rec.recover_pair(j, rows[1][0])
                except ValueError:
                    pass
                else:
                    raise AssertionError("Se repitió una copia de la nube")
                exp.assert_not_called()
                j.cloud51 = []

                # Returns simulated data without access to the supplier.
                def fake(batch, repair, parent56, reason56):
                    l, r, _, row, _ = batch[0]
                    vid = key(str(j.minutes) + str([(str(l), str(r), row[0], row[4])]))
                    path = j.root / (vid + ".mp4")
                    path.write_bytes(repair[4])
                    csv = path.with_suffix(".csv")
                    csv.write_text(reason56, encoding="utf8")
                    with j.db:
                        j.db.execute(
                            "insert into video values(?,?,?,?,?,?,?,0)",
                            (vid, str(l), str(r), 60, path.name, sha(path), sha(csv)),
                        )

                exp.side_effect = fake
                assert rec.recover_pair(j, rows[1][0])
                assert not rec.recover_pair(j, rows[0][0])
                assert not inc.prepare(j, rows, None)
                assert exp.call_count == (1 if same else 2)
                states = [x[0] for x in j.db.execute("select status from incident51 order by b")]
                assert states == ["Recuperado", "Cubierto" if same else "Recuperado"]
print("OK recuperación 56")
