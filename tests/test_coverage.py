# Exercise coverage behavior in an isolated test environment.
from pathlib import Path
from tempfile import TemporaryDirectory

from trisbackup.backup import coverage as c

a = "2026-12-27 14:15:46"
b = "2026-12-27 14:15:47"
k = ("id", a, b)
assert c.parse("Hueco en índice SD · " + a + " / " + b) == (a, b)
assert not c.parse("Hueco · x")
assert "breve" in c.describe("DemoCam", k) and "breve" not in c.describe(
    "DemoCam", ("id", a, b[:-2] + "49")
)
r = c.measure([[(0, 6), (4, 9), (10, 12)], [(0, 9), (10, 16)], [(9, 10), (9, 10)]])
assert r["covered"] == 11 and r["pending"] == 4 and r["pct"] == 68.75 and len(r["gaps"]) == 1
assert not c.measure([[], [], []])
with TemporaryDirectory() as root:
    d = Path(root)
    assert c.changes(d, [k, k], ["error", "error"], True) == ([k], ["error"])
    assert c.changes(d, [k], ["error"], True) == ([], [])
    assert c.changes(d, [], [], False) == ([], [])
    assert c.changes(d, [], ["error"], True) == ([], [])
    c.changes(d, [], [], True)
    assert c.changes(d, [k], ["error"], True) == ([], ["error"])
    assert c.changes(d, [("other", a, b)], [], True)[0]
    print("OK cobertura y persistencia")
    assert c.pending_notice(d, "cam", [[1, 2]])
    assert not c.pending_notice(d, "cam", [[1, 2]])
    assert not c.pending_notice(d, "cam", [])
    assert c.pending_notice(d, "cam", [[1, 2]])
