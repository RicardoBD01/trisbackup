# Recover overlapping recordings as distinct alternate takes.

import subprocess

from trisbackup.backup import incidents as inc
from trisbackup.backup.engine import dt, key, require, sha
from trisbackup.messages import message_text

ALT = message_text("recover_clips.alternate_take_same_time_different_footage")
MAIN = message_text("recover_clips.partial_recovery_complete_packets_only")


# Looks for fragments related to the incident.
def related(db, selected):

    rows = db.execute("""SELECT s.*,i.reason FROM source s JOIN incident51 i USING(id)
      WHERE i.status IN ('En cuarentena','Reintentar') AND i.reason IN
      ('Archivo truncado','Solapamiento') ORDER BY s.b""").fetchall()
    for outer, inner in zip(rows, rows[1:]):
        if (
            outer[3] == inner[3] == 0
            and selected in (outer[0], inner[0])
            and outer[-1] == message_text("engine.truncated_file")
            and inner[-1] == message_text("cycle.overlap")
            and outer[1] < inner[1] < inner[2] <= outer[2]
        ):
            return outer[:-1], inner[:-1]


# Decods available video data.
def decode(j, part):
    # A sample of each image, without saving it onto disc.
    cmd = [
        j.ff,
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-f",
        "hevc",
        "-i",
        "pipe:0",
        "-vf",
        "scale=32:18,format=gray",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    r = subprocess.run(
        cmd,
        input=part[4],
        capture_output=True,
        timeout=90,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    require(
        not r.returncode and len(r.stdout) == part[3] * 576,
        message_text("recover_clips.could_not_check_all_frames"),
    )
    return [r.stdout[i : i + 576] for i in range(0, len(r.stdout), 576)]


# Compare select recordings.
def compare(first, second, offset):
    require(
        0 <= offset and offset + len(second) <= len(first) and second,
        message_text("recover_clips.segments_cannot_be_compared"),
    )
    aligned = first[offset : offset + len(second)]
    if aligned == second:
        return "igual"
    # A compression change or partial coincident does not allow another copy.
    known = set(first)
    if any(frame in known for frame in second):
        return "dudoso"
    distinct = sum(
        sum(abs(a - b) for a, b in zip(x, y)) > 12 * 576 for x, y in zip(aligned, second)
    )
    return "distinto" if distinct >= 0.9 * len(second) else "dudoso"


# Looks at the identity and information about its origin.
def inspect(j, rows):
    parts = []
    for i, b, e, m, h, n in rows:
        j.check()
        p = j.raw / (i + ".h26x")
        require(
            0 < n <= 64 * 1024**2 and p.stat().st_size == n and sha(p) == h,
            message_text("recover_clips.check_the_local_original_before_recovery"),
        )
        chunks, note = inc.recover(p.read_bytes(), dt(b), dt(e), None)
        require(
            len(chunks) == 1 and chunks[0][0] == dt(b) and chunks[0][3] <= 18000,
            message_text("recover_clips.clock_discontinuity"),
        )
        parts.append(chunks[0])
    outer, inner = parts
    b, e, rate = outer[:3]
    require(
        b < inner[0] < inner[1] <= e and inner[2] == rate,
        message_text("recover_clips.the_timestamps_do_not_allow_these_takes"),
    )
    other = j.db.execute(
        "select 1 from source where id not in (?,?) and b<? and e>? limit 1",
        (rows[0][0], rows[1][0], str(e), str(b)),
    ).fetchone()
    require(
        not other, message_text("recover_clips.another_original_covers_this_interval_check_its")
    )
    offset = round((inner[0] - b).total_seconds() * rate)
    verdict = compare(decode(j, outer), decode(j, inner), offset)
    if verdict == "igual":
        start = round(offset * 8000 / rate)
        require(
            inner[4] in outer[4]
            and outer[5][start : start + len(inner[5])] == inner[5]
            and bool(outer[5]) == bool(inner[5]),
            message_text("recover_clips.matching_video_but_different_audio_both_originals"),
        )
    else:
        require(
            verdict == "distinto",
            message_text("recover_clips.partial_match_skipping_duplicate_copy"),
        )
    return parts, verdict


# Reforms overlapping shots and identifies different images.
def recover_pair(j, selected):
    rows = related(j.db, selected)
    if not rows:
        return False
    parts, verdict = inspect(j, rows)
    ids = [
        key(str(j.minutes) + str([(str(p[0]), str(p[1]), row[0], row[4])]))
        for row, p in zip(rows, parts)
    ]
    b, e = parts[0][:2]
    allowed = {ids[0]} if verdict == "igual" else set(ids)
    for (vid,) in j.db.execute("select id from video where b<? and e>?", (str(e), str(b))):
        require(
            vid in allowed,
            message_text("recover_clips.another_video_already_covers_this_interval_no"),
        )
    require(
        not any(l < e and r > b for l, r in getattr(j, "cloud51", ())),
        message_text("recover_clips.this_interval_is_already_backed_up_check"),
    )
    for idx, (row, part, vid) in enumerate(zip(rows, parts, ids)):
        if vid not in allowed:
            continue
        j.check()
        j.export(
            [(part[0], part[1], 0, row, [])],
            repair=part,
            parent56=ids[0] if idx else None,
            reason56=ALT if idx else MAIN,
        )
        stored = j.db.execute("select path,hash,csvhash from video where id=?", (vid,)).fetchone()
        require(stored, message_text("recover_clips.recovery_unconfirmed"))
        p = j.root / stored[0]
        require(
            sha(p) == stored[1] and sha(p.with_suffix(".csv")) == stored[2],
            message_text("recover_clips.local_copy_changed"),
        )
    for idx, (row, part) in enumerate(zip(rows, parts)):
        same = idx and verdict == "igual"
        detail = (
            message_text("recover_clips.included_in_the_main_recording")
            if same
            else ALT
            if idx
            else MAIN
        )
        detail += message_text(
            "recover_clips.from_to_s_original_kept",
            f"{part[0]:%H:%M:%S}",
            f"{part[1]:%H:%M:%S}",
            f"{part[3] / part[2]:.2f}",
        )
        inc.report(
            j,
            row,
            message_text("clips.alternate_take")
            if idx and not same
            else message_text("recover_clips.clocks_match"),
            message_text("incidents.covered") if same else message_text("incidents.recovered"),
            detail,
            [ids[0 if same else idx]],
        )
    return True
