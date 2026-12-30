# Coordinate camera download, cloud verification and retention.
import contextlib
import ctypes
import json
import msvcrt
import sqlite3
import threading
import time
import winreg
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path

import win32cred as cred

from trisbackup.backup import coverage as cov
from trisbackup.backup.engine import Backup, dt, require
from trisbackup.backup.retries import Agenda, retryable
from trisbackup.cameras import access as access_module
from trisbackup.cloud.accounts import CloudAccount, gather, match, reconcile
from trisbackup.messages import message_text
from trisbackup.ui import state as state_module

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


# Read or update the autostart entry to Windows.
def startup(exe, enable=None, name="TrisBackup5"):
    cmd = '"' + str(exe) + '" --automatico'
    # Fresh Windows profiles may not have a Run key. Reads never create it.
    if enable:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, cmd)
        return True
    access = winreg.KEY_QUERY_VALUE
    if enable is False:
        access |= winreg.KEY_SET_VALUE
    try:
        handle = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN, 0, access)
    except FileNotFoundError:
        return False
    with handle as k:
        try:
            value = winreg.QueryValueEx(k, name)[0]
        except FileNotFoundError:
            value = ""
        if enable is False and value == cmd:
            winreg.DeleteValue(k, name)
            return False
        return value == cmd


# Keeps the equipment up while transferring them.
@contextlib.contextmanager
def awake(enabled, log):
    fn = ctypes.windll.kernel32.SetThreadExecutionState
    if enabled:
        ok = fn(0x80000001)
        log(
            message_text("cycle.automatic_sleep_suspended")
            if ok
            else message_text("cycle.error_windows_could_not_prevent_sleep")
        )
    try:
        yield
    finally:
        if enabled:
            fn(0x80000000)
            log(message_text("cycle.power_settings_restored"))


# Check if the video and index pair are checked.
def verified(base, cam, job, client):
    # Each exported interval must cover the raw timeline, and both files should be present.
    inv = client.inventory()
    good = set()
    bad = set()
    ranges = {}
    with contextlib.closing(sqlite3.connect(base / "cloud.sqlite")) as db:
        for vid, b, e, m, p, h, ch, protect in job.db.execute("SELECT * FROM video"):
            day = b[:10]
            if m != job.minutes:
                bad.add(day)
                continue
            row = db.execute(
                "SELECT data FROM catalog WHERE account=? AND code=?",
                (cam["account"], cam["id"] + "/" + vid),
            ).fetchone()
            fs = json.loads(row[0])["files"] if row else []
            if [f["sha"] for f in fs] != [h, ch] or not all(
                f.get("rid") and match(inv.get(f["path"]), f) for f in fs
            ):
                bad.add(day)
                continue
            good.add(day)
            ranges.setdefault(day, []).append((dt(b), dt(e)))
    for b, e in job.db.execute("SELECT b,e FROM source"):
        day = b[:10]
        cur = dt(b)
        for l, r in sorted(ranges.get(day, [])):
            if l <= cur < r:
                cur = r
        if cur < dt(e):
            bad.add(day)
    return good - bad


# Translates the transfer measurements to progress events.
def meter(kind, name, notify):
    start = time.monotonic()
    last = 0
    reused = 0

    # The outstanding work of today's selection continues.
    def resume(n):
        nonlocal reused, start
        reused += n
        if reused == n:
            start = time.monotonic()

    # Updating the visible data from the synchronization.
    def update(done, total):
        nonlocal last, start, reused
        now = time.monotonic()
        if not done:
            start = now
            reused = 0
        if done and done < total and now - last < 0.35:
            return
        last = now
        speed = max(0, done - reused) / max(0.001, now - start)
        eta = str(T(seconds=int(max(0, total - done) / speed))) if speed else "…"
        notify(
            dict(
                kind=kind,
                name54=name,
                rate36=speed,
                elapsed36=now - start,
                bytes29=done,
                total=total,
                pct=min(100, 100 * done / total) if total else 100,
                text=message_text(
                    "cycle.mb_mbps_remaining",
                    f"{name}",
                    f"{done / 1000000.0:.1f}",
                    f"{total / 1000000.0:.1f}",
                    f"{speed * 8e-06:.2f}",
                    f"{eta}",
                )
                if total >= 1000000
                else (
                    name + "    " + state_module.size(done) + " / " + state_module.size(total)
                    if total
                    else name + message_text("cycle.no_pending_transfers", before=" ")
                ),
            )
        )

    update.clip54 = lambda b, e, m: notify(dict(kind="clip54", begin54=b, end54=e, index54=m))
    update.left36 = lambda n: notify(dict(remaining36=n))
    update.plan36 = lambda n, b: notify(dict(queue36=kind, count=n, size=b, name=name))
    update.file = lambda **kw: notify(dict(kind="upload-file", **kw))
    update.cloud52 = lambda cid, end: notify(dict(stage52="cloud", cid=cid, end=end, why=""))
    update.paired = lambda title: notify({"pair28": title})
    update.resume = resume
    return update


# Identifies the combination of camera, account and destination.
def scope30(cam):
    return message_text("cycle.entire_sd_card") if cam.get("entire30") else cam["start"]


# Order the download for risk of overwrite on the card.
def priority(cam, job):
    start = D(2000, 1, 1) if cam.get("entire30") else dt(cam["start"])
    last = job.db.execute("SELECT v FROM state WHERE k='cursor5'").fetchone()
    if last:
        state = json.loads(last[0])
        if state["from"] == scope30(cam):
            return max(start, dt(state["end"]))
    return start


# Runs a coordinated download and backup cycle.
def cycle(
    base,
    rc,
    cams,
    active,
    stop,
    log,
    notify,
    preview=False,
    prevent=True,
    until=None,
    factory=CloudAccount,
    secret=None,
    allow_cleanup=True,
):
    errors = []
    cuts = set()
    jobs = {}
    finished = threading.Event()
    pending = threading.Event()

    # Identifies the authorized origin of the data.
    def source37(text, cam):
        if text.startswith(message_text("cycle.issue", after=" ")):
            notify(dict(incident51=text, name=cam["name"]))
            if message_text("cycle.quarantined") in text:
                errors.append(cam["name"] + " · " + text)
        gap = cov.parse(text)
        if gap:
            key = (cam["id"], *gap)
            if key not in cuts:
                cuts.add(key)
                log(text)
                notify(dict(coverage37=key, name=cam["name"]))
            return
        report(text)

    # Transforms cycle advance to event consumer.
    def report(text):
        if text.startswith(
            (
                message_text("cycle.gap"),
                message_text("cycle.overlap"),
                message_text("cycle.no_recordings"),
                message_text("cycle.not_found"),
                message_text("cycle.check_the_backup"),
                message_text("cycle.limit_exceeded"),
                "ERROR",
                message_text("cycle.kept_because_it_changed"),
            )
        ):
            errors.append(text)
        log(text)

    # Searches and communicates the case to the complainant.
    def fail(name, e):
        report("ERROR · " + name + " · " + str(e)[:260])

    with awake(prevent and not preview, report), contextlib.ExitStack() as stack:
        for c in cams:
            if not c["direct"]:
                continue
            folder = Path(c["dir"])
            try:
                if preview and not (folder / "history.sqlite").exists():
                    continue
                folder.mkdir(parents=True, exist_ok=True)
                lock = stack.enter_context((folder / "process.lock").open("a+b"))
                lock.seek(0)
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    raise ValueError(
                        message_text("cycle.another_process_is_using_the_catalog_wait")
                    )
                j = Backup(folder, c["mins"], lambda text, c=c: source37(text, c), stop.is_set)
                stack.callback(j.db.close)
                j.only31 = c.get("only31")
                j.size31 = c.get("size31", 0)
                j.batch31 = c.get("batch31", 0)
                if not j.only31:
                    j.skip31 = {
                        tuple(json.loads(v))
                        for (v,) in j.db.execute(
                            "select v from state where k like ?",
                            ("tanda31:" + str(c.get("account")) + ":%",),
                        )
                    }
                from trisbackup.backup import batches as batches_module

                j.cloud51 = batches_module.spans(base, c) if c.get("account") else []
                j.stage52 = lambda stage, end, why, c=c: notify(
                    dict(stage52=stage, cid=c["id"], end=str(end), why=why)
                )
                jobs[c["id"]] = j
            except Exception as e:
                fail(c["name"], e)
        clients = {}
        for a, cs in active:
            try:
                if any(c["direct"] and c["id"] not in jobs for c in cs):
                    report(
                        message_text("cycle.account_on_hold", after=" ")
                        + a["alias"]
                        + message_text("cycle.check_the_camera_alert", before=" ")
                    )
                    continue
                clients[a["id"]] = factory(base, a, rc, stop.is_set)
            except Exception as e:
                fail(a["alias"], e)
        ok = set()
        schedule = Agenda(base)
        blocked = set()

        # Run the task in a background thread.
        def worker():
            while not stop.is_set():
                pending.wait()
                pending.clear()
                final = finished.is_set()
                for a, cs in active:
                    client = clients.get(a["id"])
                    if not client or stop.is_set():
                        continue
                    queued = None
                    try:
                        aid = a["id"]
                        queued = schedule.all().get(aid) if not preview else None
                        if queued and queued[1] > time.time():
                            if aid not in blocked:
                                report(
                                    message_text("cycle.waiting", after=" ")
                                    + a["alias"]
                                    + " · "
                                    + str(D.fromtimestamp(queued[1]))[:19]
                                )
                            blocked.add(aid)
                            continue
                        client.progress = meter("up", a["alias"], notify)
                        report(
                            (
                                message_text("cycle.preview", after=" ")
                                if preview
                                else message_text("cycle.cloud", after=" ")
                            )
                            + a["alias"]
                        )
                        if not final and not gather(cs)[0]:
                            continue
                        defer = (
                            not allow_cleanup
                            or not final
                            or bool(errors)
                            or bool(cuts)
                            or bool(queued)
                            or bool(blocked)
                        )
                        reconcile(
                            base,
                            a,
                            cs,
                            client,
                            report,
                            preview,
                            not preview and not defer,
                            stop.is_set,
                            defer=defer,
                        )
                        if queued:
                            if final:
                                schedule.clear(aid)
                                report(message_text("cycle.retry_complete", after=" ") + a["alias"])
                            blocked.add(aid)
                        if final and aid not in blocked:
                            ok.add(aid)
                    except InterruptedError:
                        raise
                    except Exception as e:
                        if not preview and retryable(e):
                            schedule.defer(a, e, report)
                            blocked.add(a["id"])
                        elif not preview and queued:
                            schedule.clear(a["id"])
                        fail(a["alias"], e)
                        notify(dict(end35="up", failed35=True))
                if final:
                    return

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(worker)
            try:
                if not preview:
                    if jobs:
                        pending.set()
                    ordered = sorted(
                        (c for c in cams if c["id"] in jobs),
                        key=lambda c: priority(c, jobs[c["id"]]),
                    )
                    if len(ordered) > 1:
                        report(
                            message_text("cycle.download_priority", after=" ")
                            + " → ".join(c["name"] for c in ordered)
                        )
                    for c in ordered:
                        j = jobs.get(c["id"])
                        if not j:
                            continue
                        if stop.is_set():
                            raise InterruptedError()
                        try:
                            report(message_text("cycle.checking", after=" ") + c["name"])
                            pwd = (
                                ""
                                if c.get("link41") == access_module.REMOTE
                                else secret(c)
                                if secret
                                else cred.CredRead(
                                    "TrisBackup4/" + c["id"], cred.CRED_TYPE_GENERIC, 0
                                )["CredentialBlob"].decode("utf-16le")
                            )
                            j.ready = pending.set
                            j.progress = meter("down", c["name"], notify)
                            j.entire30 = c.get("entire30", False)
                            start = D(2000, 1, 1) if j.entire30 else dt(c["start"])
                            last = j.db.execute("SELECT v FROM state WHERE k='cursor5'").fetchone()
                            if (
                                last
                                and not until
                                and c.get("link41", access_module.LOCAL) == access_module.LOCAL
                            ):
                                state = json.loads(last[0])
                                if state["from"] == scope30(c):
                                    start = max(start, dt(state["end"]) - T(hours=2))
                                    j.rolling = True
                            j.report_block = lambda block, c=c: notify(
                                dict(
                                    kind="block29",
                                    cid=c["id"],
                                    block=state_module.block_info(c["name"], *block, c["mins"])
                                    if block and not j.size31
                                    else None,
                                )
                            )
                            if j.only31 and j.db.execute("select count(*) from source").fetchone()[
                                0
                            ] == len(j.only31):
                                report(
                                    message_text(
                                        "cycle.batch_already_downloaded_reusing_local_clips"
                                    )
                                )
                                j.render(True)
                                now = D.now()
                            else:
                                now = access_module.dispatch(
                                    j,
                                    c,
                                    base,
                                    lambda: j.sync(c["ip"], c["user"], pwd, start, until),
                                    start,
                                    until,
                                    pwd=pwd,
                                )
                            covered = getattr(j, "last_downloaded", now)
                            if not until and covered:
                                with j.db:
                                    j.db.execute(
                                        "INSERT OR REPLACE INTO state VALUES(?,?)",
                                        (
                                            "cursor5",
                                            json.dumps({"from": scope30(c), "end": str(covered)}),
                                        ),
                                    )
                            pending.set()
                        except InterruptedError:
                            raise
                        except Exception as e:
                            fail(c["name"], e)
                            notify(dict(end35="down", failed35=True))
            finally:
                finished.set()
                pending.set()
            future.result()
        if stop.is_set():
            raise InterruptedError()
        for c in cams:
            j = jobs.get(c["id"])
            a = c["account"]
            if not allow_cleanup or not j or not (c.get("localdays") or c.get("localgb")):
                continue
            if a not in ok or errors or cuts or blocked:
                report(message_text("cycle.local_cleanup_skipped_due_to_unresolved_issues"))
                continue
            try:
                eligible = verified(base, c, j, clients[a])
                j.maintain(c.get("localdays", 0), c.get("localgb", 0), D.now(), eligible, preview)
            except Exception as e:
                fail(c["name"], e)
    return errors


# Managing the accounts that are expecting a reattempt.
def retry_due(base, rc, active, stop, log, notify, prevent=True, factory=CloudAccount):
    # A passing limited to outstanding accounts with no camera and no cleaning.
    schedule = Agenda(base)
    errors = []
    for a, cs in active:
        if stop.is_set():
            raise InterruptedError()
        aid = a["id"]
        q = schedule.all().get(aid)
        if not q or q[1] > time.time():
            continue
        try:
            with awake(prevent, log):
                client = factory(base, a, rc, stop.is_set)
                client.progress = meter("up", a["alias"], notify)
                log(message_text("cycle.retrying", after=" ") + a["alias"])
                reconcile(base, a, cs, client, log, False, False, stop.is_set, defer=True)
                require(
                    reconcile(base, a, cs, client, log, True, False, stop.is_set, defer=True)
                    == (0, 0),
                    message_text("cycle.changes_remain_after_retry"),
                )
                schedule.clear(aid)
                log(message_text("cycle.retry_complete", after=" ") + a["alias"])
        except InterruptedError:
            raise
        except Exception as e:
            if retryable(e):
                schedule.defer(a, e, log)
            else:
                schedule.clear(aid)
            errors.append(a["alias"] + " · " + str(e))
            log("ERROR · " + errors[-1])
    return errors


# Managing the accounts that are expecting a reattempt.
def wait_pending(
    base,
    rc,
    active,
    stop,
    log,
    notify,
    prevent,
    seconds,
    record,
    factory=CloudAccount,
    watch46=None,
    wake51=None,
):
    deadline = time.monotonic() + seconds
    while not stop.is_set():
        left = deadline - time.monotonic()
        if left <= 0:
            return
        if wake51 and wake51.is_set():
            wake51.clear()
            log(message_text("cycle.reconnected_checking_pending_recordings"))
            return
        if watch46 and watch46():
            log(message_text("cycle.vms_completed_export_detected_checking_backups"))
            return
        due = Agenda(base).next(active)
        if due is None or due - time.time() >= left:
            if watch46 or wake51:
                stop.wait(min(5, left))
                continue
            stop.wait(left)
            return
        if (watch46 or wake51) and due - time.time() > 5:
            stop.wait(5)
            continue
        if stop.wait(max(0, due - time.time())):
            return
        begin = str(D.now())[:19]
        notify({"retry28": True})
        errors = retry_due(base, rc, active, stop, log, notify, prevent, factory)
        record(begin, errors)
