# Exercise batches behavior in an isolated test environment.
from contextlib import closing
from datetime import timedelta as T
from pathlib import Path
from tempfile import TemporaryDirectory

from trisbackup.backup.batches import load, path, plan, save, select, uncovered
from trisbackup.backup.engine import Backup, dt

c = dict(id="a", account="b", dir="prueba", start="2026-12-25 21:15:00")
s = dt(c["start"])
r = [[str(s + T(minutes=i)), str(s + T(minutes=i + 1)), 6000000] for i in range(4)]
assert select(r, s, s + T(minutes=4), 12) == r[:2]
assert select(r, s + T(minutes=1), s + T(minutes=3), 24) == r[1:3]
assert list(uncovered(r, [(s, s + T(minutes=2))])) == r[2:]
try:
    select(r, s, s + T(minutes=4), 5)
    assert False
except ValueError:
    pass
with TemporaryDirectory() as tmp:
    p = path(Path(tmp), c, "plan")
    job = plan(c, r, 10, 12)
    save(p, job)
    assert load(p) == job and path(Path(tmp), dict(c, account="otra"), "plan") != p
    j = Backup(tmp, 10)
    with closing(j.db):
        j.size31 = 12
        with j.db:
            j.db.executemany(
                "insert into source values(?,?,?,0,?,?)",
                [(str(i), b, e, "", n) for i, (b, e, n) in enumerate(r)],
            )
        out = []

        # Save the select range at the chosen destination.
        def export(batch):
            out.append((batch[0][0], batch[-1][1]))
            return 1

        j.export = export
        assert j.render() == 2 and out[0][1] == out[1][0] and out[-1][1] == s + T(minutes=4)
print("OK")
