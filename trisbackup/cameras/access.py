# Retrieve protected camera credentials for local access.
from trisbackup.backup import exports as exports_module
from trisbackup.backup import provenance as provenance_module
from trisbackup.messages import message_text

"""Importación de archivos terminados del cliente VMS. Sin contraseñas de VMS."""
import contextlib
import os
import re
import sqlite3
import time
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path

from trisbackup.backup.engine import key, require

BOTH = message_text("access.local_vms")
LOCAL = message_text("access.local")
REMOTE = message_text("historical_import.cloudid_via_vms")
AUTO = message_text("access.automatic_local_and_vms")


# Determines the storage path of the record source.
def folder():
    return Path(os.getenv("ProgramFiles", "C:/Program Files")) / "VMS/data/users/admin/downloads"


# Check that the file corresponds to the set up camera.
def binding(path, ip, expected=""):
    p = Path(path)
    require(
        p.is_absolute() and p.is_dir() and p.name.lower() == "downloads",
        message_text("access.choose_the_vms_user_s_downloads_folder"),
    )
    db = p.parent / "devices.db"
    require(db.is_file(), message_text("access.vms_catalog_not_found_next_to_the"))
    with contextlib.closing(
        sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    ) as cx:
        rows = cx.execute(
            "SELECT Name,CloudID FROM Devices WHERE Address=? AND LoginType=2", (ip,)
        ).fetchall()
    require(len(rows) == 1, message_text("access.edit_the_camera_in_vms_and_select"))
    name, sn = rows[0]
    require(
        re.fullmatch(r"[a-fA-F0-9]{16}", sn or "") and name,
        message_text("access.unsupported_cloudid_profile"),
    )
    require(
        not expected or expected == key(sn.lower()),
        message_text("access.vms_id_changed_check_the_link"),
    )
    return name, sn.lower()


# Associates the action or profile to its destination.
def bind(c, path, serial):
    name, sn = binding(path, c["ip"])
    require(
        sn == serial.strip().lower(), message_text("access.cloudid_differs_from_the_vms_profile")
    )
    return dict(vms41=str(Path(path).resolve()), serial41=key(sn), alias41=name)


# Separates the segments of an export as per the video's watch.
def segments(f, check):
    # Combined downloads have export date. Read the clock of each GOP.
    with f.open("rb") as src:
        first = None
        fps = 0
        frames = audio = pos = start = 0
        while True:
            head = src.read(16)
            if not head or head[:3] != b"\0\0\1":
                if head:
                    pad = 1024 - pos % 1024
                    src.seek(pos)
                    require(
                        not src.read(pad).strip(b"\xff\0"),
                        message_text("access.vms_invalid_block_padding"),
                    )
                    pos = src.tell()
                if first:
                    require(
                        frames and (not audio or abs(audio / 8000 - frames / fps) < 2),
                        message_text("access.vms_incomplete_audio"),
                    )
                    yield first, first + T(seconds=max(1, round(frames / fps))), start, pos - start
                    first = None
                    frames = audio = 0
                    start = pos
                if not head:
                    break
                continue
            k = head[3]
            h = 16 if k == 252 else 8
            require(
                k in (252, 253, 249, 250) and len(head) >= h,
                message_text("access.vms_invalid_packet"),
            )
            n = int.from_bytes(head[h - (2 if k in (249, 250) else 4) : h], "little")
            if k == 252:
                check()
                t = int.from_bytes(head[8:12], "little")
                stamp = D(
                    2000 + (t >> 26),
                    (t >> 22) & 15,
                    (t >> 17) & 31,
                    (t >> 12) & 31,
                    (t >> 6) & 63,
                    t & 63,
                )
                if not first:
                    first = stamp
                    fps = head[5]
                require(
                    1 <= fps <= 60 and head[5] == fps and head[4] == 3,
                    message_text("access.unsupported_vms_video_format"),
                )
            require(
                first is not None and 0 < n <= 4194304,
                message_text("access.vms_start_of_video_missing"),
            )
            if k == 250:
                audio += n
            if k in (252, 253):
                frames += 1
            pos += h + n
            src.seek(pos)
            require(
                pos <= os.fstat(src.fileno()).st_size,
                message_text("access.incomplete_vms_download"),
            )


# Locates downloads that match the VMS profile.
def files(c, check, log):
    folder41 = Path(c["vms41"])
    name, sn = binding(folder41, c["ip"], c["serial41"])
    require(name == c["alias41"], message_text("access.the_vms_name_changed_link_it_again"))
    pattern = re.compile(re.escape(name) + r"_(?:1_\d{14}|0_\d{8}_\d{6})\.h265", re.I)
    for f in sorted(folder41.iterdir()):
        if not pattern.fullmatch(f.name) or f.is_symlink() or not f.is_file():
            continue
        stat = f.stat()
        if time.time() - stat.st_mtime < 15 or stat.st_size == 0:
            continue
        try:
            parts = list(segments(f, check))
            require(
                stat.st_mtime_ns == f.stat().st_mtime_ns and stat.st_size == f.stat().st_size,
                message_text("access.vms_is_still_writing_the_file"),
            )
            require(
                parts and all(n % 1024 == 0 and n < 512 * 1024**2 for _, _, _, n in parts),
                message_text("access.file_is_incomplete_or_too_large"),
            )
        except InterruptedError:
            raise
        except (OSError, ValueError) as ex:
            log(message_text("access.vms_deferred", after=" ") + f.name + " · " + str(ex))
            continue
        for b, e, offset, n in parts:
            yield f, b, e, offset, n, stat.st_mtime_ns


# Registers valid exports as back-up fragments.
def ingest(job, c, base, start, until=None, index=False):
    from trisbackup.backup import batches as batches_module
    from trisbackup.cameras.card import anchor

    rows = []
    skip = 0
    size = 0
    cap = c.get("batch31", 0) * 1000000
    intervals = batches_module.spans(base, c)
    plan = getattr(job, "only31", None)
    wanted = {(b, n) for b, e, n in plan} if plan else None
    expected = job.db.execute("SELECT v FROM state WHERE k='device'").fetchone()
    require(
        not expected or expected[0] == c["serial41"],
        message_text("access.local_camera_identity_differs_from_the_cloudid"),
    )
    candidates = exports_module.unique(
        (
            item
            for item in (job.extra47 if hasattr(job, "extra47") else files(c, job.check, job.log))
            if item[1] >= start
            and (not until or item[2] <= until)
            and (wanted is None or (str(item[1]), item[4]) in wanted)
        ),
        job.check,
        job.log,
    )
    for f, b, e, offset, n, mtime in candidates:
        job.check()
        if (
            b < start
            or (until and b >= until)
            or (wanted is not None and (str(b), n) not in wanted)
        ):
            continue
        if job.db.execute("SELECT 1 FROM source WHERE b=?", (str(b),)).fetchone() or any(
            l <= b < r for l, r in intervals
        ):
            skip += 1
            continue
        if rows and b < rows[-1][2]:
            continue
        if (
            not index
            and cap
            and size + n + getattr(getattr(job, "parallel47", None), "used", 0) > cap
        ):
            if hasattr(job, "extra47"):
                break
            require(rows, message_text("access.increase_the_mb_limit_per_check"))
            break
        if rows and b < rows[-1][2]:
            continue
        if (until and e > until) or (str(b), str(e)) in getattr(job, "skip31", set()):
            continue
        if job.db.execute(
            "SELECT 1 FROM source WHERE b<? and e>?", (str(e), str(b))
        ).fetchone() or any(l < e and b < r for l, r in intervals):
            job.log(message_text("access.vms_overlapping_interval_skipped", after=" ") + str(b))
            continue
        rows.append((f, b, e, offset, n, mtime))
        size += n
    if index:
        return [
            dict(BeginTime=str(b), EndTime=str(e), FileLength=hex(n // 1024))
            for f, b, e, offset, n, mtime in rows
        ]
    job.log(
        message_text("access.cloudid_via_vms_to_import_already_indexed", f"{len(rows)}", f"{skip}")
    )
    if wanted:
        require(
            {(str(b), n) for _, b, _, _, n, _ in rows} == wanted,
            message_text("access.vms_batch_changed_refresh_pending"),
        )
    if not rows:
        job.log(message_text("access.vms_no_new_files_download_from_playback"))
    progress = getattr(job, "progress", lambda *_: None)
    done = 0
    for f, b, e, offset, n, mtime in rows:
        job.check()

        # Copy the selected content to the requested destination.
        def copy(dst):
            with f.open("rb") as src, dst.open("wb") as out:
                src.seek(offset)
                while out.tell() < n:
                    buf = src.read(min(n - out.tell(), 1024 * 1024))
                    require(buf, message_text("access.vms_truncated_file"))
                    job.check()
                    out.write(buf)
                    progress(done + out.tell(), size)
            require(f.stat().st_mtime_ns == mtime, message_text("access.vms_file_changed"))

        anchor(job, b)
        job.add(key("vms41/" + c["serial41"] + "/" + str(b)), b, e, 2, n, copy)
        done += n
    if rows and not expected:
        with job.db:
            job.db.execute("INSERT OR IGNORE INTO state VALUES('device',?)", (c["serial41"],))
    job.collecting30 = False
    job.render(bool(plan) or until is not None)
    job.last_downloaded = None
    return D.now()


# Select local, remote or combination download as per profile.
def dispatch(job, c, base, local, start, until=None, index=False, pwd=None):
    from trisbackup.cameras import identity as identity_module

    if c.get("link41") in identity_module.MODES:
        return identity_module.run(job, c, start, until, index, pwd)
    mode = c.get("link41", LOCAL)
    if mode == provenance_module.VPN:
        job.vpn46 = True
        try:
            provenance_module.guard(c["ip"])
            return local()
        finally:
            job.vpn46 = False
    if mode == BOTH:
        if index or getattr(job, "only31", None):
            return local()
        from trisbackup.backup.parallel_import import run

        return run(job, c, base, local, start, until)
    if mode == LOCAL:
        return local()
    if mode == AUTO:
        try:
            result = local()
        except (ConnectionError, TimeoutError):
            job.check()
            job.log(message_text("access.no_local_access_checking_vms_downloads"))
        else:
            return result
    job.check()
    from trisbackup.backup import historical_import as historical_import_module

    if not index and historical_import_module.enabled(c):
        from concurrent.futures import ThreadPoolExecutor
        from tempfile import TemporaryDirectory

        from trisbackup.backup.parallel_import import Parallel

        with TemporaryDirectory(dir=job.root) as tmp, ThreadPoolExecutor(1) as pool:
            proc = Parallel(job, c, base, start, until, pool, Path(tmp))
            job.parallel47 = proc
            try:
                proc.remaining()
            finally:
                del job.parallel47
            job.last_downloaded = None
            return D.now()
    return ingest(job, c, base, start, until, index)
