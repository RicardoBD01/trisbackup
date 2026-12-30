# Exercise estimates behavior in an isolated test environment.
from tempfile import TemporaryDirectory

from trisbackup.backup.estimates import Progress, estimate, remaining, size, tooltip

rows = [
    ("2026-12-25 23:55:00", "2026-12-26 00:00:00", 2000000),
    ("2026-12-26 00:00:00", "2026-12-26 00:05:00", 2000000),
    ("2026-12-26 00:05:00", "2026-12-26 00:10:00", 2000000),
    ("2026-12-26 00:15:00", "2026-12-26 00:20:00", 2000000),
]
assert estimate(rows, 60, 0) == (3, 8000000)
assert estimate(rows, 0, 3) == (4, 8000000)
for t, m in [(60, 0), (5, 0), (0, 3), (0, 8)]:
    assert remaining(rows, t, m) == [estimate(rows[i:], t, m)[0] for i in range(len(rows) + 1)]
assert size(273) == "273 B"
with TemporaryDirectory() as tmp:
    x = Progress(tmp)
    assert x.eta(5) is None
    for k in ("up", "down"):
        x.observe(dict(queue36=k, count=2, size=4000000, name=k))
        x.observe(dict(kind=k, total=4000000, pct=50, rate36=1000000, elapsed36=2))
    assert x.eta(2000000, 2000000) == 4 and "Nube" in x.text() and "Tarjeta" in x.text()
    x.observe(dict(errors=[]))
    assert not x.text() and Progress(tmp).rates == x.rates
    tip = tooltip(
        {
            k: dict(text="DemoCam", pct=50, total=4000000, done=2000000, speed=1000000)
            for k in ("down", "up")
        },
        "",
    )
    assert "↓" in tip and "↑" in tip and "8.0 Mbps" in tip and len(tip) < 115
