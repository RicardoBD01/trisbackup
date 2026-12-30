# Import complete VMS files from before the scheduled backup start.

from uuid import uuid4

from trisbackup.backup import batches as batches_module
from trisbackup.backup.engine import dt, key, require
from trisbackup.cameras.card import anchor
from trisbackup.messages import message_text


# Check if historic importation is permitted.
def enabled(c):
    from trisbackup.cameras import access as v

    return (
        c.get("past48", False)
        and not c.get("entire30")
        and c.get("link41") in (v.BOTH, v.REMOTE, v.AUTO)
        and not c.get("only31")
    )


# Prepare data and resources for historic imports.
def prepare(proc):
    from trisbackup.backup.parallel_import import copy

    c, j = proc.c, proc.job
    if not enabled(c):
        return
    start = dt(c["start"])
    known = j.db.execute("select v from state where k='device'").fetchone()
    require(
        (known and known[0] == c["serial41"])
        or (not known and c.get("link41") == message_text("historical_import.cloudid_via_vms")),
        message_text("historical_import.confirm_the_camera_s_identity_before_importing"),
    )
    spans = batches_module.spans(proc.base, c)
    limit = c.get("batch31", 0) * 1000000
    edge = None
    for x in proc.candidates():
        j.check()
        f, b, e, off, n, stamp = x
        if e > start or (edge and b < edge):
            continue
        if any(l < e and r > b for l, r in spans):
            continue
        if j.db.execute("select 1 from source where b<? and e>?", (str(e), str(b))).fetchone():
            continue
        if j.db.execute("select 1 from state where k=?", ("expired:" + str(b.date()),)).fetchone():
            continue
        if limit and proc.used + n > limit:
            j.log(message_text("historical_import.vms_limit_reached_for_this_check_earlier"))
            break
        dest = proc.tmp / (uuid4().hex + ".tmp")
        proc.history.append((x, proc.pool.submit(copy, x, dest, j.check)))
        proc.used += n
        edge = e
    if proc.history:
        j.log(
            message_text(
                "historical_import.vms_preparing_clips_before_the_start_date",
                f"{len(proc.history)}",
            )
        )


# Confirm prepared results without repeating the work.
def commit(proc):
    if not proc.history:
        return
    j, c = proc.job, proc.c
    for item, task in proc.history:
        j.check()
        f, b, e, off, n, stamp = item
        ready = task.result()
        if j.db.execute("select 1 from source where b<? and e>?", (str(e), str(b))).fetchone():
            continue
        anchor(j, b)
        with j.db:
            for stamp48 in (str(b), str(e)):
                j.db.execute(
                    "insert or ignore into state values(?,?)",
                    ("anchor30:" + str(j.minutes) + ":" + stamp48, stamp48),
                )
                j.db.execute(
                    "insert or ignore into state values(?,?)", ("history48:" + stamp48, stamp48)
                )
            j.db.execute("insert or ignore into state values('device',?)", (c["serial41"],))
        j.add(key("vms41/" + c["serial41"] + "/" + str(b)), b, e, 2, n, lambda p: ready.replace(p))
    j.log(message_text("historical_import.vms_earlier_clips_imported", f"{len(proc.history)}"))
    proc.history = []
