# Exercise state behavior in an isolated test environment.
import contextlib
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from trisbackup.backup.engine import Backup
from trisbackup.ui.state import block_info, description, latest, size

assert [size(n) for n in [0, 999, 2829, 30554147]] == ["0 B", "999 B", "2.83 KB", "30.55 MB"]
with TemporaryDirectory() as tmp:
    d = Path(tmp)
    j = Backup(d, 60, lambda s: None, lambda: False)
    reports = []
    j.report_block = reports.append
    j.export = lambda batch: True
    with contextlib.closing(j.db):
        # Incorporates an item into the status test register.
        def add(n, b, e):
            with j.db:
                j.db.execute(
                    "INSERT INTO source VALUES(?,?,?,?,?,?)",
                    (str(n), "2026-12-26 " + b, "2026-12-26 " + e, 0, "", 1),
                )

        add(1, "22:17:09", "22:31:49")
        j.render()
        assert "45 min 20 s" in description(block_info("Entrada", *reports[-1], 60))
        add(2, "22:31:49", "23:17:09")
        j.render()
        assert reports[-1] is None
        add(3, "23:21:00", "23:23:03")
        j.render()
        assert "57 min 57 s" in description(block_info("Entrada", *reports[-1], 60))
    a = [dict(id="a", alias="test")]
    c = [dict(id="c", account="a", name="Cam")]
    pair = dict(
        end="2026-12-26 22:27:10", files=[dict(path="x.mp4", rid="1"), dict(path="x.csv", rid="2")]
    )

    # Save the status test changes for the next session.
    def save():
        with contextlib.closing(sqlite3.connect(d / "cloud.sqlite")) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS catalog(account,code,data,PRIMARY KEY(account,code))"
            )
            db.execute(
                "INSERT OR REPLACE INTO catalog VALUES(?,?,?)", ("a", "c/vid", json.dumps(pair))
            )
            db.commit()

    save()
    assert "fin del video" in latest(d, a, c)
    pair["verified29"] = "2026-12-26 22:33:33"
    save()
    assert latest(d, a, c).endswith("22:33:33")
    assert (
        not latest(d, [], c)
        and not latest(d, a, [])
        and not latest(d, a, [dict(c[0], detached=True)])
    )
    pair["files"][1]["attempt"] = True
    save()
    assert not latest(d, a, c)
print("OK")
