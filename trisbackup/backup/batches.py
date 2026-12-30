# Select unprotected SD intervals and resume historical backup batches.
from trisbackup.cameras import access as access_module
from trisbackup.messages import message_text

"""Inventario SD y tandas explícitas por cámara y destino."""
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime as D
from pathlib import Path

import win32cred as cred

from trisbackup.backup.engine import Backup, dt, require
from trisbackup.system.layout import scope_directory


# Identifies the combination of camera, account and destination.
def scope(c):
    parts = [
        c["id"],
        c["account"],
        scope_directory(c),
        c["start"],
        c.get("cloud", ""),
        bool(c.get("entire30")),
    ]
    if c.get("link41", access_module.LOCAL) != access_module.LOCAL:
        parts.extend([c["link41"], c.get("serial41")])
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:24]


# Determines the storage path of the collection of recordings.
def path(base, c, key):
    prefix = {"indice": "index", "plan": "plan"}[key]
    return base / (prefix + "-" + scope(c) + ".json")


# Reforms the saved status of the collection of recordings.
def load(p):
    return json.loads(p.read_text(encoding="utf8")) if p.exists() else {}


# Validate and save the current settings.
def save(p, x):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(x), encoding="utf8")
    tmp.replace(p)


# Check back intervals.
def spans(base, c):
    result = []
    db = base / "cloud.sqlite"
    if db.exists():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as cx:
            if cx.execute("select 1 from sqlite_master where name='catalog'").fetchone():
                for code, raw in cx.execute(
                    "select code,data from catalog where account=?", (c["account"],)
                ):
                    if not code.startswith(c["id"] + "/"):
                        continue
                    x = json.loads(raw)
                    if len(x["files"]) != 2 or not all(
                        f.get("rid") and not f.get("attempt") for f in x["files"]
                    ):
                        continue
                    f = next(f for f in x["files"] if f["path"].endswith(".mp4"))
                    p = Path(f["path"])
                    result.append(
                        (D.strptime(p.parent.name + p.name[:6], "%Y-%m-%d%H%M%S"), dt(x["end"]))
                    )
    return sorted(result)


# Excludes fragments that have been covered.
def uncovered(rows, intervals):
    # Avoid repeating a fragment if there's cover, even partial.
    i = 0
    for b, e, n in rows:
        while i < len(intervals) and intervals[i][1] <= dt(b):
            i += 1
        if i == len(intervals) or intervals[i][0] >= dt(e):
            yield [b, e, n]


# Building an inventory of the record collection.
def scan(base, c, stop, log, force=False):
    p = path(base, c, "indice")
    if not force and p.exists() and time.time() - p.stat().st_mtime < 86400:
        return load(p)
    j = Backup(c["dir"], c["mins"], log, stop.is_set)
    try:
        pwd = (
            ""
            if c.get("link41") == access_module.REMOTE
            else cred.CredRead("TrisBackup4/" + c["id"], cred.CRED_TYPE_GENERIC, 0)[
                "CredentialBlob"
            ].decode("utf-16le")
        )
        start = dt(c["start"])
        last = j.db.execute("select max(b) from source").fetchone()[0]
        cutoff = max(start, dt(last)) if last else start
        j.entire30 = True
        data = access_module.dispatch(
            j,
            c,
            base,
            lambda: j.sync(c["ip"], c["user"], pwd, D(2000, 1, 1), until=cutoff, only_index=True),
            D(2000, 1, 1),
            cutoff,
            True,
            pwd=pwd,
        )
        existing = set(j.db.execute("select b,e from source"))
        rows = [
            [r["BeginTime"], r["EndTime"], int(r["FileLength"], 16) * 1024]
            for r in data
            if (r["BeginTime"], r["EndTime"]) not in existing
        ]
        info = dict(rows=list(uncovered(rows, spans(base, c))), stamp=str(D.now())[:19])
        save(p, info)
        return info
    finally:
        j.db.close()


# Gets an active selection of the collection of recordings.
def select(rows, b, e, limit):
    require(e > b, message_text("batches.end_date_must_be_after_the_start"))
    require(1 <= limit <= 1000000, message_text("batches.choose_between_and_mb_per_batch"))
    total = 0
    out = []
    for r in rows:
        if dt(r[0]) < b or dt(r[1]) > e:
            continue
        if total + r[2] > limit * 10**6:
            require(
                out,
                message_text(
                    "batches.the_first_clip_requires_at_least_mb", f"{(r[2] + 999999) // 1000000}"
                ),
            )
            break
        out.append(r)
        total += r[2]
    require(out, message_text("batches.no_complete_clips_in_this_interval"))
    return out


# Prepare a range with selection boundaries.
def plan(c, rows, minutes, mb):
    require(
        1 <= minutes <= 1440 and (mb == 0 or 5 <= mb <= 4000),
        message_text("batches.enter_to_minutes_or_to_mb_per"),
    )
    return dict(scope=scope(c), rows=rows, mins=minutes, mb=mb)


# Keep the original camera or provider error intact for alert routing and translation.
def batch_failure(errors, fallback):
    for error in errors:
        if error.startswith("ERROR · "):
            return error
    return fallback + " " + errors[0] if errors else fallback


# Download the selected clips and verify every uploaded video and index.
def run(base, rc, c, a, job, stop, log, notify):
    from trisbackup.backup.cycle import cycle

    require(
        job["scope"] == scope(c) and a["id"] == c["account"],
        message_text("batches.destination_changed_check_camera_settings"),
    )
    token = hashlib.sha256(
        json.dumps({k: job[k] for k in ("scope", "rows", "mins", "mb")}, sort_keys=True).encode()
    ).hexdigest()[:20]
    folder = Path(c["dir"]) / "Batches" / token
    rows = job["rows"]
    clone = dict(
        c,
        dir=str(folder),
        mins=job["mins"],
        size31=job["mb"],
        batch31=0,
        entire30=False,
        start=rows[0][0],
        only31=rows,
    )
    with closing(
        sqlite3.connect((Path(c["dir"]) / "history.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as cx:
        identity = cx.execute("select v from state where k='device'").fetchone()
    if not identity and c.get("link41") == access_module.REMOTE:
        identity = (c["serial41"],)
    require(identity, message_text("batches.check_the_camera_connection_before_continuing"))
    j = Backup(folder, job["mins"])
    with closing(j.db), j.db:
        j.db.execute("insert or ignore into state values('device',?)", identity)
    errors = cycle(
        base,
        rc,
        [clone],
        [(a, [clone])],
        stop,
        log,
        notify,
        until=dt(rows[-1][1]),
        allow_cleanup=False,
    )
    if stop.is_set():
        raise InterruptedError()
    with closing(sqlite3.connect(folder / "history.sqlite")) as cx:
        vids = [c["id"] + "/" + x[0] for x in cx.execute("select id from video")]
        require(
            cx.execute("select count(*) from source").fetchone()[0] == len(rows) and vids,
            batch_failure(
                errors, message_text("batches.clips_missing_check_whether_they_are_still")
            ),
        )
    with closing(sqlite3.connect(base / "cloud.sqlite")) as cx:
        for code in vids:
            v = cx.execute(
                "select data from catalog where account=? and code=?", (a["id"], code)
            ).fetchone()
            require(
                v and all(f.get("rid") and not f.get("attempt") for f in json.loads(v[0])["files"]),
                batch_failure(
                    errors, message_text("batches.batch_unverified_check_the_connection_and_account")
                ),
            )
    with closing(sqlite3.connect(Path(c["dir"]) / "history.sqlite")) as cx, cx:
        cx.executemany(
            "insert or replace into state values(?,?)",
            (("tanda31:" + a["id"] + ":" + b, json.dumps([b, e])) for b, e, n in rows),
        )
    p = path(base, c, "indice")
    info = load(p)
    info["rows"] = list(uncovered(info.get("rows", []), spans(base, c)))
    save(p, info)
    path(base, c, "plan").unlink(missing_ok=True)
    return errors
