# Exercise transfers behavior in an isolated test environment.
from trisbackup.ui.transfers import State, percent

s = State()


# Attends to regular update of the transfer test.
def tick(k, n):
    s.observe(dict(kind=k, total=1000, text=k, pct=n))


tick("down", 45)
tick("up", 0)
s.observe(dict(kind="upload-file", camera="DemoCam"))
tick("up", 0)
assert "DemoCam" in s.describe("up")
tick("up", 99.999)
assert "DemoCam" in s.describe("up") and "DemoCam" not in s.describe("down")
assert percent(99.999) == "99,9 %" and s.rows["down"]["pct"] == 45
s.observe(dict(kind="upload-file", checking=True))
assert "Verificando" in s.describe("up")
s.observe(dict(end35="up", failed35=True))
assert list(s.rows) == ["down"]
tick("up", 0)
assert "DemoCam" not in s.describe("up")
tick("down", 100)
assert list(s.rows) == ["up"]
tick("up", 100)
assert not s.rows
for e in [dict(reset=True), dict(errors=[]), dict(retry28=True)]:
    tick("down", 2)
    tick("up", 70)
    s.observe(e)
    assert not s.rows

from trisbackup.backup.cycle import meter

u = meter("up", "demo cloud", s.observe)
u(0, 345000000)
u.file(camera="DemoCam", account="demo cloud")
u(0, 345000000)
assert "DemoCam" in s.describe("up") and "demo cloud" in s.describe("up")
u(345000000, 345000000)
assert not s.rows
