# Exercise grouping behavior in an isolated test environment.

from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from trisbackup.backup.engine import sha
from trisbackup.cloud.catalog import atomic, folder, records
from trisbackup.playback.timeline import timeline


# Implements the operation of the grouping test and communicates its result.
def run(base):
    accounts = []
    for aid in ("a", "b"):
        ac = dict(id=aid * 32, alias=aid, provider="onedrive")
        accounts.append(ac)
        root = folder(base, ac)
        root.mkdir(parents=True, exist_ok=True)
        p = root / "test.csv"
        p.write_bytes(b"csv")
        digest = sha(p)
        p.rename(root / (digest + ".csv"))
        entries = []
        for ident, minutes, scope in [
            ("12345678", 10, "Prueba"),
            ("12345678", 60, "Casa"),
            ("87654321", 60, "Casa"),
        ]:
            start = datetime(2026, 12, 25, 12)
            group = ac["id"] + "/" + scope + "/DemoCam_" + ident
            path = group + "/2026-12-25/120000_" + str(minutes) + "min_" + "a" * 16 + ".mp4"
            entries.append(
                dict(
                    name="DemoCam",
                    scope=scope,
                    mins=minutes,
                    files=[dict(path=path, size=5)],
                    group=group + "/" + str(minutes),
                    csvsha=digest,
                    b=str(start),
                    e=str(start + timedelta(minutes=minutes)),
                    moves=0,
                )
            )
        atomic(root / "index.json", dict(entries=entries))
    vs = records(base, accounts)
    assert len(vs) == 6 and len(timeline(vs)) == 4
    assert len(set(v["name"] for v in vs)) == 2
    assert all(v["mins"] == 60 for v in timeline(vs))
    assert len(timeline(vs, vs[0])) == 5
    print("OK")


with TemporaryDirectory() as tmp:
    run(Path(tmp))
