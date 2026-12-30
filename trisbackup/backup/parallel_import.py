# Reconcile VMS imports with concurrent camera downloads.


import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime as D
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from trisbackup.backup import exports as exports_module
from trisbackup.backup import historical_import as historical_import_module
from trisbackup.backup.engine import dt, key, require
from trisbackup.cameras import access as v
from trisbackup.messages import message_text


# Builds the inventory of parallel importation.
def scan(c, check, log):
    return list(v.files(c, check, log))


# Copy the selected content to the requested destination.
def copy(item, dest, check):
    f, b, e, offset, n, stamp = item
    require(
        shutil.disk_usage(dest.parent).free > n + 400000000,
        message_text("parallel_import.not_enough_space_to_import_from_vms"),
    )
    with f.open("rb") as src, dest.open("xb") as out:
        src.seek(offset)
        while out.tell() < n:
            check()
            part = src.read(min(n - out.tell(), 1048576))
            require(part, message_text("parallel_import.vms_incomplete_export"))
            out.write(part)
    require(f.stat().st_mtime_ns == stamp, message_text("parallel_import.vms_export_changed"))
    return dest


# Coordinates the production of VMS files with local download.
class Parallel:
    # Initialize this object's state and dependencies.
    def __init__(self, job, c, base, start, until, pool, tmp):
        self.job, self.c, self.base, self.start, self.until, self.pool, self.tmp = (
            job,
            c,
            base,
            start,
            until,
            pool,
            tmp,
        )
        self.future = pool.submit(scan, c, job.check, job.log)
        self.history = []
        self.queue = []
        self.left = None
        self.used = 0

    # Select elements that meet the conditions of the operation.
    def candidates(self):
        if not hasattr(self, "items"):
            try:
                self.items = exports_module.unique(
                    (
                        x
                        for x in self.future.result()
                        if (
                            x[1] >= self.start
                            or (
                                historical_import_module.enabled(self.c)
                                and x[2] <= dt(self.c["start"])
                            )
                        )
                        and (not self.until or x[2] <= self.until)
                    ),
                    self.job.check,
                    self.job.log,
                )
            except InterruptedError:
                raise
            except Exception as exc:
                self.job.log("ERROR · VMS · " + str(exc))
                self.items = []
        return self.items

    # Reserve an interval to avoid processing twice.
    def reserve(self, data, pending, tag):
        from trisbackup.backup import batches as batches_module

        j = self.job
        require(
            j.db.execute("select v from state where k='device'").fetchone()[0]
            == self.c["serial41"],
            message_text("parallel_import.camera_at_this_ip_does_not_match"),
        )
        cloud = batches_module.spans(self.base, self.c)
        choices = {str(x[1]): x for x in self.candidates()}
        self.left = []
        known = [(dt(r["BeginTime"]), dt(r["EndTime"])) for r in data]
        for x in choices.values():
            if x[1] < self.start:
                continue
            if not any(l < x[2] and r > x[1] for l, r in known):
                self.left.append(x)
        local = []
        self.queue = []
        self.used = sum(pending.values())
        for r in data:
            name = r["FileName"]
            item = choices.pop(r["BeginTime"], None)
            if (
                item
                and name in pending
                and "[M]" not in name
                and item[4] == pending[name]
                and str(item[2]) == r["EndTime"]
                and not any(l < item[2] and h > item[1] for l, h in cloud)
                and not j.db.execute(
                    "select 1 from source where b<? and e>?", (r["EndTime"], r["BeginTime"])
                ).fetchone()
            ):
                dest = self.tmp / (uuid4().hex + ".tmp")
                self.queue.append((r, item, self.pool.submit(copy, item, dest, j.check)))
                del pending[name]
            else:
                local.append(r)
        if not self.history:
            historical_import_module.prepare(self)
        if self.queue:
            j.log(
                message_text(
                    "parallel_import.local_vms_importing_in_parallel_to_download",
                    f"{len(self.queue)}",
                    f"{len(pending)}",
                )
            )
        return local

    # Confirm prepared results without repeating the work.
    def commit(self):
        j = self.job
        for r, item, task in self.queue:
            j.check()
            _, b, e, _, n, _ = item
            ready = task.result()
            j.add(
                key("vms41/" + self.c["serial41"] + "/" + str(b)),
                b,
                e,
                2,
                n,
                lambda p: ready.replace(p),
            )
        self.queue = []
        historical_import_module.commit(self)

    # Computes what remains to be transferred.
    def remaining(self):
        j = self.job
        limit = self.c.get("batch31", 0) * 1000000
        if self.left is None and historical_import_module.enabled(self.c):
            if not self.history:
                historical_import_module.prepare(self)
            if self.history:
                historical_import_module.commit(self)
                j.render(False)
        items = (
            [x for x in self.candidates() if x[1] >= self.start] if self.left is None else self.left
        )
        if not items or (limit and self.used >= limit):
            return
        j.extra47 = items
        try:
            v.ingest(j, self.c, self.base, self.start, self.until)
        finally:
            del j.extra47


# Implements the parallel importation operation and communicates its result.
def run(job, c, base, local, start, until):
    with TemporaryDirectory(dir=job.root) as tmp, ThreadPoolExecutor(1) as pool:
        proc = Parallel(job, c, base, start, until, pool, Path(tmp))
        job.parallel47 = proc
        try:
            try:
                now = local()
            except (ConnectionError, TimeoutError):
                job.log(
                    message_text(
                        "parallel_import.error_local_connection_unavailable_checking_vms_files"
                    )
                )
                proc.left = None
                proc.used = sum(x[4] for x, _ in proc.history)
                proc.remaining()
                job.last_downloaded = None
                return D.now()
            cursor = job.last_downloaded
            proc.remaining()
            job.last_downloaded = cursor
            return now
        finally:
            del job.parallel47
