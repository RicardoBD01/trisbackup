# Track alternate recordings without overwriting verified clips.

import csv
import hashlib
import io
import json
from datetime import datetime
from pathlib import Path

from trisbackup.messages import message_text

LABEL = message_text("clips.alternate_take")
DETAIL = message_text("clips.different_footage_at_the_same_time_select")


# Contrasts the reference of the take with the index and the original print.
def evidence(db, root):
    root = Path(root).resolve()
    candidates = db.execute("""
        SELECT i.id,i.b,i.e,s.hash,v.id,v.b,v.e,v.path,v.csvhash,v.minutes
        FROM incident51 i JOIN source s ON s.id=i.id AND s.b=i.b AND s.e=i.e
        JOIN video v ON v.b=s.b
        WHERE (i.status='Cubierto' AND i.reason='Solapamiento'
               OR i.status='Recuperado' AND i.reason='Reloj coincidente')
          AND EXISTS (SELECT 1 FROM video parent WHERE parent.b<v.b AND parent.e>=v.e)
    """).fetchall()
    matches = {}
    for sid, b, e, digest, vid, left, right, path, ch, mins in candidates:
        try:
            expected = hashlib.sha256(
                (str(mins) + str([(left, right, sid, digest)])).encode()
            ).hexdigest()
            if expected != vid or not digest:
                continue
            mp4 = (root / path).resolve()
            index = mp4.with_suffix(".csv").resolve()
            if not all(p.is_relative_to(root) and p.is_file() for p in (mp4, index)):
                continue
            if index.stat().st_size > 8388608:
                continue
            data = index.read_bytes()
            if hashlib.sha256(data).hexdigest() != ch:
                continue
            (row,) = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
            if not row[message_text("clips.reason_for_closing")].startswith(LABEL + " · "):
                continue
            if (
                row[message_text("clips.original_start")],
                row[message_text("clips.original_end")],
                row[message_text("clips.original_sha")],
                row[message_text("clips.from_camera")],
                row[message_text("clips.camera_end_time")],
            ) != (b, e, digest, left, right):
                continue
            matches.setdefault(sid, []).append(vid)
        except (ValueError, OSError, KeyError, TypeError, AttributeError, csv.Error, RuntimeError):
            continue
    return {sid: ids[0] for sid, ids in matches.items() if len(ids) == 1}


# Reinstates an alternative photo reference without duplicating the video.
def restore(db, root):
    found = evidence(db, root)
    if not found:
        return 0
    with db:
        result = db.executemany(
            """UPDATE incident51 SET reason=?,status='Recuperado',
            detail=?,parts=?,updated=? WHERE id=? AND
            ((status='Cubierto' AND reason='Solapamiento')
              OR (status='Recuperado' AND reason='Reloj coincidente'))""",
            [
                (LABEL, DETAIL, json.dumps([vid]), str(datetime.now())[:19], sid)
                for sid, vid in found.items()
            ],
        )
    return result.rowcount
