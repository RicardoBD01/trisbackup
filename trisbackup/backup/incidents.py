# Record damaged or overlapping clips for review.

import json
import sqlite3
from contextlib import closing
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path

from trisbackup.messages import message_text

dt = D.fromisoformat


# Creating incident monitoring boards.
def init(db):
    db.executescript("""CREATE TABLE IF NOT EXISTS incident51(
 id TEXT PRIMARY KEY,b TEXT,e TEXT,reason TEXT,status TEXT,detail TEXT,parts TEXT,updated TEXT);
 CREATE TABLE IF NOT EXISTS checked51(id TEXT PRIMARY KEY,signature TEXT);""")


# Registers the incident with the context of the operation.
def report(j, row, reason, status, detail, parts=()):
    i, b, e = row[:3]
    record = (reason, status, detail, json.dumps(parts))
    if (
        j.db.execute(
            "select reason,status,detail,parts from incident51 where id=?", (i,)
        ).fetchone()
        == record
    ):
        return
    with j.db:
        j.db.execute(
            "insert or replace into incident51 values(?,?,?,?,?,?,?,?)",
            (i, b, e, *record, str(D.now())[:19]),
        )
    j.log(message_text("incidents.event", str(b), reason, status, detail))


# Extract the time recorded from the camera flow.
def read_clock(raw, p):
    t = int.from_bytes(raw[p + 8 : p + 12], "little")
    return D(
        2000 + (t >> 26), (t >> 22) & 15, (t >> 17) & 31, (t >> 12) & 31, (t >> 6) & 63, t & 63
    )


# Trying to get the operation up and running.
def recover(raw, start, end, next_begin):

    pos = 0
    frames = []
    sound = []
    marks = []
    rate = 0
    lost = 0
    while pos < len(raw):
        if raw[pos : pos + 3] != b"\0\0\1":
            if len(raw) - pos <= 65536 and not raw[pos:].strip(b"\xff\0"):
                break
            raise ValueError(message_text("incidents.unknown_packet_format"))
        if pos + 4 > len(raw):
            break
        kind = raw[pos + 3]
        h = 16 if kind == 252 else 8
        if kind not in (249, 250, 252, 253):
            raise ValueError(message_text("incidents.unrecognized_header"))
        if pos + h > len(raw):
            break
        p = pos + h
        n = int.from_bytes(raw[p - (2 if kind in (249, 250) else 4) : p], "little")
        if n <= 0 or n > 4194304:
            raise ValueError(message_text("incidents.invalid_packet_length"))
        if p + n > len(raw):
            lost = p + n - len(raw)
            break
        if kind == 252:
            if raw[pos + 4] != 3 or (rate and raw[pos + 5] != rate):
                raise ValueError(message_text("incidents.codec_or_frame_rate_changed"))
            rate = raw[pos + 5]
            if not 1 <= rate <= 60:
                raise ValueError(message_text("incidents.invalid_frequency"))
            stamp = read_clock(raw, pos)
            if (
                not marks
                or abs((stamp - marks[-1][1]).total_seconds() - (len(frames) - marks[-1][0]) / rate)
                >= 1.5
            ):
                marks.append((len(frames), stamp))
        if kind == 250:
            if raw[pos + 4 : pos + 6] != bytes([14, 2]):
                raise ValueError(message_text("incidents.unknown_audio_format"))
            sound.append(raw[p : p + n])
        if kind in (252, 253):
            frames.append(raw[p : p + n])
        pos = p + n
    if not marks or marks[0][0] != 0 or abs((marks[0][1] - start).total_seconds()) > 1:
        raise ValueError(message_text("incidents.no_reliable_start_time"))
    audio = b"".join(sound)
    if audio and abs(len(audio) / 8000 - len(frames) / rate) >= 2:
        raise ValueError(message_text("incidents.audio_and_video_out_of_sync"))
    parts = []
    notes = []
    if lost:
        notes.append(message_text("incidents.incomplete_final_packet_missing_bytes", f"{lost}"))
    for idx, (first, b) in enumerate(marks):
        last = marks[idx + 1][0] if idx + 1 < len(marks) else len(frames)
        e = b + T(seconds=(last - first) / rate)
        if idx:
            prev = parts[-1][1]
            if b < prev:
                raise ValueError(
                    message_text("incidents.clock_moved_backward_keeping_the_original")
                )
            if b > prev:
                notes.append(
                    message_text("incidents.no_footage_from_to", f"{prev.time()}", f"{b.time()}")
                )
        if e > end + T(seconds=60) or b < start or (next_begin and e > next_begin + T(seconds=1)):
            raise ValueError(message_text("incidents.uncertain_time_boundaries"))
        if next_begin and e > next_begin:
            e = next_begin
        if b >= e:
            raise ValueError(message_text("incidents.invalid_interval"))
        snd = audio[round(first * 8000 / rate) : round(last * 8000 / rate)]
        if audio and not snd:
            raise ValueError(message_text("incidents.audio_missing_from_a_segment"))
        parts.append((b, e, rate, last - first, b"".join(frames[first:last]), snd))
    notes.append(
        message_text(
            "incidents.frames_at_fps_s_usable",
            f"{len(frames)}",
            f"{rate}",
            f"{len(frames) / rate:.2f}",
        )
    )
    return parts, ". ".join(notes)


# Calculates the part that matches other recordings.
def overlap(j, b, e):
    return bool(
        j.db.execute("select 1 from video where b<? and e>? limit 1", (str(e), str(b))).fetchone()
    ) or any(l < e and r > b for l, r in getattr(j, "cloud51", ()))


# Keep complete packages that can be retrieved.
def salvage(j, row, p, next_b, reason):
    parts, detail = recover(p.read_bytes(), dt(row[1]), dt(row[2]), next_b)
    ready = []
    for part in parts:
        j.check()
        b, e = part[:2]
        if overlap(j, b, e):
            prev = j.db.execute(
                "select id from video where b=? and e=?", (str(b), str(e))
            ).fetchone()
            if not prev:
                raise ValueError(
                    message_text("incidents.another_backup_covers_this_range_skipping_to")
                )
            ready.append(prev[0])
            continue
        batch = [(b, e, 0, row, [])]
        j.new51 += j.export(batch, repair=part)
        vid = j.db.execute("select id from video where b=? and e=?", (str(b), str(e))).fetchone()
        if not vid:
            raise ValueError(message_text("incidents.could_not_verify_the_recovered_segment"))
        ready.append(vid[0])
    report(j, row, reason, message_text("incidents.recovered"), detail, ready)


# Prepare data and resources for recovery of recordings.
def prepare(j, rows, after):
    from trisbackup.backup import clips as clips_module
    from trisbackup.backup.engine import sha, splitfile

    clips_module.restore(j.db, j.raw.parent)
    good = []
    latest = None
    j.boundaries51 = set()
    j.new51 = 0
    issues = {
        i: (status, parts)
        for i, status, parts in j.db.execute("select id,status,parts from incident51")
    }
    checked = dict(j.db.execute("select id,signature from checked51"))
    cache = []
    last_issue = False
    for index, row in enumerate(rows):
        j.check()
        i, b, e, m, digest, size = row
        begin = dt(b)
        end = dt(e)
        if after and end.date() < after.date():
            good.append(row)
            continue
        if last_issue:
            j.boundaries51.add(b)
            last_issue = False
        if latest and begin < latest:
            status, refs = issues.get(i, ("", "[]"))
            if (
                status in (message_text("incidents.recovered"), message_text("incidents.covered"))
                and refs != "[]"
                and all(
                    j.db.execute("select 1 from video where id=?", (v,)).fetchone()
                    for v in json.loads(refs)
                )
            ):
                last_issue = True
                continue
            reason = message_text("cycle.overlap")
            detail = message_text(
                "incidents.overlap_of_with_another_interval_keeping_the",
                f"{min(end, latest) - begin}",
            )
            existing = j.db.execute(
                "select 1 from video where b<=? and e>=?", (b, e)
            ).fetchone() or any(l <= begin and r >= end for l, r in getattr(j, "cloud51", ()))
            if existing or end <= latest:
                report(
                    j,
                    row,
                    reason,
                    message_text("incidents.covered")
                    if existing
                    else message_text("cycle.quarantined"),
                    detail,
                )
                continue
            # Retract the tail only if you start with a key image outside the previous copy.
            status = issues.get(i, ("",))[0]
            if status not in (
                message_text("incidents.recovered"),
                message_text("cycle.quarantined"),
            ):
                try:
                    path = j.raw / (i + ".h26x")
                    if not digest or sha(path) != digest:
                        raise ValueError(message_text("incidents.unverified_original"))
                    for offset in range(5):
                        tail = list(splitfile(path, begin, end, [latest + T(seconds=offset)]))[-1]
                        if tail[0] >= latest:
                            break
                    if tail[0] < latest or overlap(j, *tail[:2]):
                        raise ValueError(
                            message_text("incidents.no_separate_segment_outside_the_overlap")
                        )
                    j.new51 += j.export([(tail[0], tail[1], 0, row, [])], repair=tail)
                    vid = j.db.execute(
                        "select id from video where b=? and e=?", (str(tail[0]), str(tail[1]))
                    ).fetchone()
                    if not vid:
                        raise ValueError(message_text("incidents.could_not_verify_queue"))
                    report(
                        j,
                        row,
                        reason,
                        message_text("incidents.recovered"),
                        detail
                        + message_text("incidents.separate_video_from", before=" ", after=" ")
                        + str(tail[0]),
                        [vid[0]],
                    )
                except InterruptedError:
                    raise
                except (IndexError, ValueError, RuntimeError, OSError) as ex:
                    report(
                        j,
                        row,
                        reason,
                        message_text("cycle.quarantined"),
                        detail + " " + str(ex)[:150],
                    )
            last_issue = True
            continue
        latest = end
        if not digest:
            good.append(row)
            continue
        status, refs = issues.get(i, ("", "[]"))
        if status == message_text("incidents.recovered") and all(
            j.db.execute("select 1 from video where id=?", (v,)).fetchone()
            for v in json.loads(refs)
        ):
            last_issue = True
            continue
        if status == message_text("cycle.quarantined"):
            last_issue = True
            continue
        p = j.raw / (i + ".h26x")
        if (
            not status
            and j.db.execute("select 1 from video where b<=? and e>=? limit 1", (b, e)).fetchone()
        ):
            good.append(row)
            continue
        try:
            stat = p.stat()
            sig = f"{digest}/{stat.st_size}/{stat.st_mtime_ns}"
            if checked.get(i) != sig or status == message_text("incidents.retry"):
                if stat.st_size != size or sha(p) != digest:
                    raise ValueError(
                        message_text("incidents.local_original_changed_check_the_sd_card")
                    )
                try:
                    for _ in splitfile(p, begin, end, []):
                        pass
                except (IndexError, ValueError) as ex:
                    reason = (
                        str(ex).split(" en ")[0]
                        if isinstance(ex, ValueError)
                        else message_text("engine.truncated_file")
                    )
                    try:
                        salvage(
                            j,
                            row,
                            p,
                            dt(rows[index + 1][1]) if index + 1 < len(rows) else None,
                            reason,
                        )
                    except (ValueError, RuntimeError) as err:
                        report(j, row, reason, message_text("cycle.quarantined"), str(err)[:200])
                    last_issue = True
                    continue
                cache.append((i, sig))
                if status:
                    report(
                        j,
                        row,
                        message_text("incidents.check"),
                        message_text("incidents.validated"),
                        message_text("incidents.original_checked"),
                    )
            good.append(row)
        except InterruptedError:
            raise
        except (OSError, ValueError) as ex:
            report(
                j,
                row,
                message_text("incidents.original_unavailable"),
                message_text("cycle.quarantined"),
                str(ex)[:200],
            )
            last_issue = True
    if cache:
        with j.db:
            j.db.executemany("insert or replace into checked51 values(?,?)", cache)
    return good


# Reforms the operation about the data conserved.
def retry(folder, i):
    with closing(sqlite3.connect(Path(folder) / "history.sqlite", timeout=3)) as db, db:
        db.execute(
            "update incident51 set status='Reintentar' where id=? and status='En cuarentena'", (i,)
        )
        db.execute("delete from checked51 where id=?", (i,))
