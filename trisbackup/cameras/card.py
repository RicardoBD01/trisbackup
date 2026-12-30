# Enumerate SD card recordings for the selected time range.

from datetime import datetime

from trisbackup.messages import message_text


# Drive pages from the index and avoid repeating the boundaries.
def pages(fetch, start, end, check):
    cursor = start
    while cursor < end:
        check()
        result = fetch(cursor, end)
        if not result or result.get("Ret") not in (100, 109, 110, 111, 119):
            raise ConnectionError(message_text("card.could_not_read_the_sd_card"))
        rows = result.get("OPFileQuery") or []
        if not rows:
            return
        for row in rows:
            if (
                start
                <= datetime.fromisoformat(row["BeginTime"])
                < datetime.fromisoformat(row["EndTime"])
                <= end
            ):
                yield row
        if len(rows) < 64 and result["Ret"] != 111:
            return
        # Repeat the last start to include two events that share at the same time.
        nxt = max(datetime.fromisoformat(x["BeginTime"]) for x in rows)
        if nxt <= cursor:
            raise ValueError(message_text("card.camera_returned_the_same_sd_index_page"))
        cursor = nxt


# Determines from how far to check the card.
def first(fetch, end):
    response = fetch(datetime(2000, 1, 1), end)
    if not response or response.get("Ret") not in (100, 109, 110, 111, 119):
        raise ConnectionError(message_text("card.could_not_read_the_earliest_sd_card"))
    rows = response.get("OPFileQuery") or []
    if not rows:
        raise ValueError(message_text("card.no_complete_recordings_found_on_the_sd"))
    return min(datetime.fromisoformat(row["BeginTime"]) for row in rows)


# Determines from how far to check the card.
def anchor(job, earliest):
    field = "anchor30:" + str(job.minutes) + ":"
    prev = job.db.execute("SELECT MIN(b) FROM source").fetchone()[0]
    if prev and earliest < datetime.fromisoformat(prev):
        with job.db:
            job.db.execute("INSERT OR IGNORE INTO state VALUES(?,?)", (field + prev, prev))
