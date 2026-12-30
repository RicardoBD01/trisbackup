# Persist and read backup cycles and notices.
import datetime
import json
import sqlite3
from collections import deque
from contextlib import closing

from trisbackup.messages import message_text


# Gets the current time for record.
def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# Read the recent entries to the activity file.
def tail(path, count):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", errors="replace") as f:
        return list(deque(f, maxlen=count))


# Load available warnings.
def notices(base):
    for line in tail(base / "notices.jsonl", 160):
        try:
            data = json.loads(line)
            if len(data) == 3:
                yield tuple(data)
        except (ValueError, TypeError):
            continue


# Add an alert to the persistent track record.
def notice(base, row):
    try:
        with (base / "notices.jsonl").open("a", encoding="utf8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


# Searches the states of the high up at sqlite.
class Store:
    # Initialize this object's state and dependencies.
    def __init__(self, base):
        self.path = base / "uploads.sqlite"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS uploads(id text primary key,at text,camera text,account text,path text,bytes integer,state text)"
            )
            db.execute("CREATE TABLE IF NOT EXISTS origin46(id TEXT PRIMARY KEY, source TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS uploads33 ON uploads(account,path,bytes,camera)")
            db.execute(
                "UPDATE uploads SET state='Interrumpida' WHERE state IN ('Subiendo','Verificando','En espera')"
            )
            if (
                not db.execute("select 1 from uploads limit 1").fetchone()
                and (base / "cloud.sqlite").exists()
            ):
                try:
                    profile = json.loads((base / "profiles.json").read_text(encoding="utf8"))
                    names = {c["id"]: c["name"] for c in profile["cams"]}
                    labels = {a["id"]: a["alias"] for a in profile["accounts"]}
                    with closing(
                        sqlite3.connect((base / "cloud.sqlite").as_uri() + "?mode=ro", uri=True)
                    ) as catalog:
                        for aid, code, raw in catalog.execute(
                            "select account,code,data from catalog"
                        ):
                            obj = json.loads(raw)
                            if aid not in labels:
                                continue
                            for f in obj["files"]:
                                if f.get("rid") and not f.get("attempt"):
                                    if obj.get("source46"):
                                        db.execute(
                                            "INSERT OR IGNORE INTO origin46 VALUES(?,?)",
                                            (aid + code + f["path"], obj["source46"]),
                                        )
                                    db.execute(
                                        "insert or ignore into uploads values(?,?,?,?,?,?,?)",
                                        (
                                            aid + code + f["path"],
                                            obj.get("verified29", message_text("history.previous")),
                                            names.get(
                                                code.split("/")[0], message_text("accounts.camera")
                                            ),
                                            labels[aid],
                                            f["path"],
                                            f["size"],
                                            message_text("authorization.verified"),
                                        ),
                                    )
                except (ValueError, KeyError, sqlite3.Error, OSError):
                    pass
        self.correct47(base)

    # Reforms the status of currently completed transfers.
    def correct47(self, base):
        # Retiring inherited labels only if the verified CSV is preserved.
        import hashlib
        from pathlib import Path

        from trisbackup.backup import provenance as provenance_module

        if not (base / "cloud.sqlite").is_file():
            return
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                if not db.execute("select 1 from origin46 where source='Mixto' limit 1").fetchone():
                    return
                with closing(
                    sqlite3.connect(
                        (base / "cloud.sqlite").resolve().as_uri() + "?mode=ro", uri=True
                    )
                ) as catalog:
                    for (raw,) in catalog.execute(
                        "select data from catalog where data like '%Mixto%'"
                    ):
                        rec = json.loads(raw)
                        if rec.get("source46") != message_text("provenance.mixed"):
                            continue
                        for f in rec["files"]:
                            if not f["path"].endswith(".csv"):
                                continue
                            path = Path(f["local"])
                            if (
                                not path.is_file()
                                or path.stat().st_size > 8388608
                                or hashlib.sha256(path.read_bytes()).hexdigest() != f["sha"]
                            ):
                                continue
                            if provenance_module.from_csv(path) != message_text(
                                "provenance.partial_source"
                            ):
                                continue
                            for item in rec["files"]:
                                db.execute(
                                    "update origin46 set source='Origen parcial' where source='Mixto' and id in (select id from uploads where path=? and bytes=?)",
                                    (item["path"], item["size"]),
                                )
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
            return

    # Keep the data in the uploading record.
    def put(self, token, item, status):
        with closing(sqlite3.connect(self.path)) as db, db:
            if item:
                db.execute(
                    "INSERT INTO origin46 VALUES(?,?)",
                    (token, item.get("source46", message_text("provenance.unknown"))),
                )
                db.execute(
                    "INSERT INTO uploads VALUES(?,?,?,?,?,?,?)",
                    (
                        token,
                        now(),
                        item["camera"],
                        item["account"],
                        item["path"],
                        item["size"],
                        status,
                    ),
                )
            else:
                db.execute("UPDATE uploads SET state=? WHERE id=?", (status, token))

    # Reforms the requested rows in the order indicated.
    def rows(self, offset=0, order=None, reverse=False, ids=False, origins=False, limit=None):
        with closing(sqlite3.connect(self.path)) as db:
            # Keep trying details. Hide the outleaked pauses.
            from trisbackup.ui.tables import textkey

            db.create_collation(
                "natural38", lambda a, b: (textkey(a) > textkey(b)) - (textkey(a) < textkey(b))
            )
            db.create_function("filename38", 1, lambda path: path.split("/")[-1])
            col = {
                message_text("history.time"): "at",
                message_text("accounts.camera"): "camera",
                message_text("activity.account"): "account",
                message_text("player.file"): "filename38(path)",
                "MB": "bytes",
                message_text("history.status"): "state",
                message_text("engine.source"): "kind46",
            }.get(order)
            sort = (
                "at DESC, u.rowid DESC"
                if not col
                else col
                + ("" if col == "bytes" else " COLLATE natural38")
                + (" DESC" if reverse else " ASC")
                + ", u.rowid DESC"
            )
            if not order or order == message_text("history.time"):
                sort = (
                    "CASE WHEN julianday(at) IS NULL THEN 1 ELSE 0 END, julianday(at) "
                    + ("ASC" if order and not reverse else "DESC")
                    + ", u.rowid DESC"
                )
            fields = ("id," if ids else "") + "at,camera,account,path,bytes,state"
            if origins:
                fields += ",coalesce((select source from origin46 where id=u.id),'Sin registro') as kind46"
            return db.execute(
                "SELECT "
                + fields
                + """ FROM uploads AS u
    WHERE state NOT IN ('En pausa','Interrumpida','Pendiente','Pendiente de verificación')
       OR NOT EXISTS (SELECT 1 FROM uploads AS v WHERE v.account=u.account AND v.path=u.path
          AND v.camera=u.camera AND v.bytes=u.bytes AND v.rowid>u.rowid)
    ORDER BY """
                + sort
                + " LIMIT ? OFFSET ?",
                (limit or (401 if ids else 400), offset),
            ).fetchall()
