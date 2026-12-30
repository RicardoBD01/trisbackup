# Fetch camera recordings and assemble validated video blocks.
import contextlib
import csv
import hashlib
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import time
import zipfile
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path

from trisbackup.backup import incidents as incidents_module
from trisbackup.backup import provenance as provenance_module
from trisbackup.cameras import card as card_module
from trisbackup.cameras import network
from trisbackup.cameras.dvr_client import DVRIPCam, SomethingIsWrongWithCamera
from trisbackup.messages import message_text
from trisbackup.system.layout import camera_layout
from trisbackup.ui import diagnostics as diagnostics_module

dt = D.fromisoformat


# Calculates the SHA - 256 print from a file.
def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


# Generates a stable key to identify the element.
def key(x):
    return hashlib.sha256(x.encode()).hexdigest()


# Stops operation if necessary condition fails.
def require(ok, msg):
    if not ok:
        raise ValueError(msg)


# Executs the camera backup operation and communicates its result.
def run(args):
    p = subprocess.run(
        args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=0x08000000
    )
    if p.returncode:
        raise RuntimeError(p.stderr.decode(errors="replace")[-550:])
    return p.stderr.decode(errors="replace")


# Separates the file into recording segments.
def pieces(path):
    data = path.read_bytes()
    p = 0
    fps = 0
    while p < len(data):
        if data[p : p + 3] != b"\0\0\1":
            require(
                len(data) - p <= 65536 and not data[p:].strip(b"\xff\x00"),
                message_text("engine.unrecognized_sd_format_in", after=" ") + path.name,
            )
            break
        require(p + 4 <= len(data), message_text("engine.truncated_file"))
        k = data[p + 3]
        h = 16 if k == 252 else 8
        require(k in (252, 253, 250, 249), message_text("engine.unknown_packet_type"))
        n = int.from_bytes(data[p + h - (2 if k in (249, 250) else 4) : p + h], "little")
        require(n > 0 and p + h + n <= len(data), message_text("engine.truncated_file"))
        if k == 252:
            require(data[p + 4] == 3, message_text("engine.this_release_requires_hevc"))
            fps = data[p + 5]
            require(1 <= fps <= 60, message_text("engine.invalid_frame_rate"))
        if k == 250:
            require(
                data[p + 4 : p + 6] == bytes([14, 2]),
                message_text("engine.unsupported_audio_format"),
            )
        if k != 249:
            yield k, fps, data[p + h : p + h + n]
        p += h + n


# Separates the file into recording segments.
def splitfile(p, b, e, edges):
    # Nearest keyframe to each target. Audio follows video to the best package.
    frames = []
    sounds = []
    marks = []
    rate = 0
    for k, f, x in pieces(p):
        if k == 250:
            sounds.append(x)
        else:
            if k == 252:
                marks.append(len(frames))
            require(
                f and (not rate or f == rate),
                message_text("engine.frame_rate_changed_within_the_clip"),
            )
            rate = f
            frames.append(x)
    require(marks and marks[0] == 0, message_text("engine.first_frame_missing"))
    N = len(frames)
    seconds = (e - b).total_seconds()
    require(
        abs(N / rate - seconds) < 3,
        message_text("engine.inconsistent_duration_in", after=" ") + p.name,
    )
    if sounds:
        require(
            abs(sum(map(len, sounds)) / 8000 - N / rate) < 2, message_text("engine.audio_mismatch")
        )
    cuts = [0]
    for t in edges:
        if b < t < e:
            cut = min(marks + [N], key=lambda i: abs(i / rate - (t - b).total_seconds()))
            if 0 < cut < N and cut > cuts[-1]:
                cuts.append(cut)
    cuts.append(N)
    for i, j in zip(cuts, cuts[1:]):
        left = b if i == 0 else b + T(seconds=i / rate)
        right = e if j == N else b + T(seconds=j / rate)
        yield (
            left,
            right,
            rate,
            j - i,
            b"".join(frames[i:j]),
            b"".join(sounds[round(len(sounds) * i / N) : round(len(sounds) * j / N)]),
        )


# Searches fragments and generates videos and their indexes.
class Backup:
    # Initialize this object's state and dependencies.
    def __init__(self, folder, minutes=60, log=print, stop=lambda: False):
        self.root = Path(folder).resolve()
        self.minutes = int(minutes)
        self.log = log
        self.stop = stop
        require(
            1 <= self.minutes <= 1440, message_text("engine.duration_must_be_between_and_minutes")
        )
        if not (self.root / "history.sqlite").exists():
            camera_layout(self.root)
        self.raw = self.root / "Originals"
        self.raw.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.root / "history.sqlite", timeout=2)
        self.db.executescript("""CREATE TABLE IF NOT EXISTS source(id TEXT PRIMARY KEY,b TEXT,e TEXT,m INTEGER,hash TEXT,bytes INTEGER);
 CREATE TABLE IF NOT EXISTS video(id TEXT PRIMARY KEY,b TEXT,e TEXT,minutes INTEGER,path TEXT,hash TEXT,csvhash TEXT,protected INTEGER DEFAULT 0);
 CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY,v TEXT);""")
        incidents_module.init(self.db)
        self.ff = shutil.which("ffmpeg") or str(
            Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "VMS/ffmpeg.exe"
        )
        require(Path(self.ff).is_file(), message_text("engine.ffmpeg_not_found_install_vms_or_add"))

    # Disrupts the process when the user requests a pause.
    def check(self):
        if self.stop():
            raise InterruptedError(message_text("engine.pause_requested"))

    # Incorporates an item into the camera backup registry.
    def add(self, id, b, e, m, size, get, expected=None):
        self.check()
        p = self.raw / (id + ".h26x")
        tmp = p.with_suffix(".part")
        old = self.db.execute("SELECT hash FROM source WHERE id=?", (id,)).fetchone()
        if old and p.is_file() and p.stat().st_size == size and sha(p) == old[0]:
            return 0
        require(
            0 < size < 512 * 1024**2 and 0 < (e - b).total_seconds() <= 3600,
            message_text("engine.unexpected_size_or_interval"),
        )
        t = time.monotonic()
        if shutil.disk_usage(self.root).free < size + 400_000_000:
            raise IOError(message_text("engine.not_enough_space"))
        self.current46 = message_text("engine.vms") if m == 2 else provenance_module.UNKNOWN
        get(tmp)
        require(
            tmp.stat().st_size == size, message_text("engine.received_size_differs_from_the_index")
        )
        digest = sha(tmp)
        require(
            not expected or digest == expected,
            message_text("engine.checksum_does_not_match_the_csv"),
        )
        # Also record the defective original to isolate while preparing.
        tmp.replace(p)
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO source VALUES(?,?,?,?,?,?)",
                (id, str(b), str(e), int(m), digest, size),
            )
            self.db.execute(
                "INSERT OR REPLACE INTO state VALUES(?,?)", ("origin46:" + id, self.current46)
            )
            self.db.execute(
                "update incident51 set status='Reintentar' where id=? and status='En cuarentena'",
                (id,),
            )
        if hasattr(self, "stage52"):
            self.stage52("sd", e, "")
        self.log(
            f"{b}  {'VMS' if m == 2 else 'Movimiento' if m else 'Regular'}   {size / 1e6:.2f} MB   {time.monotonic() - t:.1f} s"
        )
        return 1

    # Loading test material to validate processing.
    def demo(self, zpath):
        n = 0
        with zipfile.ZipFile(zpath) as z:
            rows = list(
                csv.reader(
                    z.read("index.csv" if "index.csv" in z.namelist() else "indice.csv")
                    .decode("utf-8-sig")
                    .splitlines()
                )
            )[1:]
            for r in rows:
                b, e = [dt("2026-12-24 " + x) for x in r[:2]]
                name = "20261224_" + b.strftime("%H%M%S") + "_" + r[2][0] + ".h26x"
                require(
                    z.getinfo(name).file_size == int(r[5]), message_text("engine.incorrect_size")
                )
                n += self.add(
                    key(name),
                    b,
                    e,
                    r[2] == message_text("engine.motion"),
                    int(r[5]),
                    lambda p: p.write_bytes(z.read(name)),
                    r[-1],
                )
        self.log(message_text("engine.imported_skipped", f"{n}", f"{len(rows) - n}"))
        return self.render(True)

    # Grape fragments according to established duration and size.
    def groups(self, rows):
        group = []
        end = None
        anchors = {
            x[0]
            for x in self.db.execute(
                "SELECT v FROM state WHERE k LIKE ?", ("anchor30:" + str(self.minutes) + ":%",)
            )
        }
        anchors.update(getattr(self, "boundaries51", ()))
        anchors.update(
            x[0] for x in self.db.execute("select v from state where k like 'history48:%'")
        )
        for row in rows:
            b, e = map(dt, row[1:3])
            if end and (b != end or row[1] in anchors or b.date() != dt(group[-1][1]).date()):
                if (
                    b != end
                    and row[1] not in getattr(self, "boundaries51", ())
                    and not getattr(self, "rolling", False)
                    and not self.db.execute(
                        "select 1 from state where k=?", ("history48:" + str(end),)
                    ).fetchone()
                ):
                    self.log(
                        (message_text("cycle.gap") if b > end else message_text("cycle.overlap"))
                        + f" · {end} / {b}"
                    )
                yield group
                group = []
            group.append(row)
            end = e
        if group:
            yield group

    # Refreshes the current information from the screen camera backup.
    def render(self, close=False, after=None):
        rows = list(self.db.execute("SELECT * FROM source ORDER BY b,e"))
        policy = str((self.minutes, getattr(self, "size31", 0)))
        prev = self.db.execute("SELECT v FROM state WHERE k='policy31'").fetchone()
        last = self.db.execute("SELECT e,minutes FROM video ORDER BY e DESC LIMIT 1").fetchone()
        if last and (prev[0] if prev else str((last[1], 0))) != policy:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO state VALUES('boundary31',?)", (last[0],))
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO state VALUES('policy31',?)", (policy,))
        mark = self.db.execute("SELECT v FROM state WHERE k='boundary31'").fetchone()
        self.boundary31 = dt(mark[0]) if mark else None
        self.closing52 = close
        rows = incidents_module.prepare(self, rows, after)
        groups = list(self.groups(rows))
        made = self.new51
        skip = 0
        self.open_block = None
        step = T(minutes=self.minutes)
        for gi, g in enumerate(groups):
            if after and dt(g[-1][2]).date() < after.date():
                continue
            anchor = dt(g[0][1])
            end = dt(g[-1][2])
            edges = []
            t = anchor + step
            goal = getattr(self, "size31", 0) * 1000000
            historical = bool(
                self.db.execute(
                    "select 1 from state where k=?", ("history48:" + str(anchor),)
                ).fetchone()
                and g[0][3] == 2
            )
            exact = (end - anchor) % step == T()
            if goal:
                used = 0
                for row in g:
                    left, right = map(dt, row[1:3])
                    n = row[-1]
                    while used + n >= goal:
                        cut = left + T(
                            seconds=round((right - left).total_seconds() * (goal - used) / n)
                        )
                        if not edges or cut > edges[-1]:
                            edges.append(cut)
                        used -= goal
                    used += n
                exact = bool(edges and edges[-1] == end)
            else:
                while t < end:
                    edges.append(t)
                    t += step
            boundary = getattr(self, "boundary31", None)
            if (
                boundary
                and end <= boundary
                and self.db.execute(
                    "select 1 from video where b<? and e>? limit 1", (str(end), str(anchor))
                ).fetchone()
            ):
                continue
            if boundary and end <= boundary:
                boundary = None
            if boundary and anchor < boundary:
                edges = sorted(set([boundary] + [x for x in edges if x > boundary]))
            batch = []
            for row in g:
                self.check()
                id, start, finish, m, digest, size = row
                b, e = dt(start), dt(finish)
                p = self.raw / (id + ".h26x")
                bounds = [x for x in edges if b < x < e]
                if bounds:
                    require(
                        p.stat().st_size == size and sha(p) == digest,
                        message_text("engine.damaged_original", after=" ") + start,
                    )
                    slices = [(x[0], x[1], i) for i, x in enumerate(splitfile(p, b, e, bounds))]
                else:
                    slices = [(b, e, 0)]
                if batch and any(
                    abs((b - z).total_seconds()) <= 1
                    and (len(slices) == 1 or abs((slices[0][1] - z).total_seconds()) > 1)
                    for z in bounds
                ):
                    if created := self.checked_export51(batch):
                        made += created
                    else:
                        skip += 1
                    batch = []
                for l, r, i in slices:
                    if boundary and r <= boundary:
                        continue
                    batch.append((l, r, i, row, bounds))
                    if (
                        len(slices) > i + 1
                        or r in edges
                        or (
                            len(slices) == 1
                            and any(abs((r - z).total_seconds()) <= 1 for z in bounds)
                        )
                        or r == end
                        and (
                            historical
                            or close
                            or (
                                gi < len(groups) - 1
                                and (
                                    not getattr(self, "collecting30", False)
                                    or end == dt(groups[gi + 1][0][1])
                                    or gi < len(groups) - 2
                                )
                            )
                            or exact
                        )
                    ):
                        if created := self.checked_export51(batch):
                            made += created
                        else:
                            skip += 1
                        batch = []
            if batch:
                self.open_block = (batch[0][0], batch[-1][1])
                self.log(
                    message_text(
                        "engine.last_interval_open_since_originals_saved", f"{batch[0][0]}"
                    )
                )
        if close and rows:
            end = rows[-1][2]
            if self.db.execute("select 1 from video where e=?", (end,)).fetchone():
                with self.db:
                    self.db.execute(
                        "insert or ignore into state values(?,?)",
                        ("anchor30:" + str(self.minutes) + ":" + end, end),
                    )
        if hasattr(self, "report_block"):
            self.report_block(self.open_block)
        self.log(message_text("engine.videos_created_verified_and_skipped", f"{made}", f"{skip}"))
        return made

    # Check the result before logging the video.
    def checked_export51(self, batch):
        try:
            return self.export(batch)
        except (RuntimeError, ValueError) as err:
            # Just divide with media errors. Conflicts, disc faults and
            # protected files have to stop the operation.
            message = str(err)
            if not (
                message
                in (
                    message_text("engine.invalid_boundaries_or_frame_rate"),
                    message_text("engine.incomplete_mp"),
                )
                or isinstance(err, RuntimeError)
                and any(
                    t in message.lower()
                    for t in ("invalid data", "error while decoding", "corrupt", "invalid nal")
                )
            ):
                raise
            if len(batch) > 1:
                cut = len(batch) // 2
                return self.checked_export51(batch[:cut]) + self.checked_export51(batch[cut:])
            incidents_module.report(
                self,
                batch[0][3],
                message_text("engine.conversion"),
                message_text("cycle.quarantined"),
                message_text("engine.could_not_convert_this_segment_keeping_the"),
            )
            return 0

    # Generates the MP4 and event index for the selected block.
    def export(self, batch, repair=None, *, parent56=None, reason56=None):
        b = batch[0][0]
        e = batch[-1][1]
        id = key(
            str(self.minutes) + str([(str(l), str(r), row[0], row[4]) for l, r, _, row, _ in batch])
        )
        rel = (
            Path("Videos")
            / f"{self.minutes}min"
            / b.strftime("%Y-%m-%d")
            / (b.strftime("%H%M%S") + "_" + e.strftime("%H%M%S") + "_" + id[:8] + ".mp4")
        )
        p = self.root / rel
        meta = p.with_suffix(".csv")
        old = self.db.execute(
            "SELECT hash,csvhash,protected FROM video WHERE id=?", (id,)
        ).fetchone()
        if old and p.exists() and meta.exists() and sha(p) == old[0] and sha(meta) == old[1]:
            return 0
        if parent56 and not old:
            parents = list(
                self.db.execute("select id,b,e from video where b<? and e>?", (str(e), str(b)))
            )
            require(
                repair
                and len(parents) == 1
                and parents[0][0] == parent56
                and dt(parents[0][1]) < b < e <= dt(parents[0][2])
                and not any(l < e and r > b for l, r in getattr(self, "cloud51", ())),
                message_text("engine.coverage_changed_alternate_take_canceled"),
            )
        elif not old and incidents_module.overlap(self, b, e):
            if not self.db.execute(
                "select 1 from video where b<=? and e>=?", (str(b), str(e))
            ).fetchone():
                incidents_module.report(
                    self,
                    batch[0][3],
                    message_text("cycle.overlap"),
                    message_text("cycle.quarantined"),
                    message_text("engine.part_of_this_range_is_already_in"),
                )
            return 0
        require(
            not (old and old[2]),
            message_text("engine.protected_video_changed_review", after=" ") + p.name,
        )
        require(
            not p.exists() and not meta.exists(),
            message_text("engine.a_copy_is_incomplete_or_has_changed", after=" ") + p.name,
        )
        p.parent.mkdir(parents=True, exist_ok=True)
        require(
            shutil.disk_usage(p.parent).free > sum(r[3][-1] for r in batch) * 2.3 + 100_000_000,
            message_text("engine.not_enough_space_for_conversion"),
        )
        self.log(message_text("engine.creating_to", f"{b}", f"{e.time()}"))
        with tempfile.TemporaryDirectory(dir=self.root) as temp:
            tmp = Path(temp)
            v = tmp / "v.hevc"
            a = tmp / "a.alaw"
            info = tmp / "chapters.txt"
            out = tmp / "video.mp4"
            idx = tmp / "index.csv"
            fps = frames = 0
            chapters = [";FFMETADATA1"]
            events = []
            with v.open("wb") as vo, a.open("wb") as ao:
                for l, r, i, row, edges in batch:
                    self.check()
                    source = self.raw / (row[0] + ".h26x")
                    require(
                        sha(source) == row[4],
                        message_text("engine.incorrect_hash_in", after=" ") + row[1],
                    )
                    x, y, rate, count, video, audio = (
                        repair or list(splitfile(source, dt(row[1]), dt(row[2]), edges))[i]
                    )
                    require(
                        (x, y) == (l, r) and (not fps or fps == rate),
                        message_text("engine.invalid_boundaries_or_frame_rate"),
                    )
                    fps = rate
                    start = frames
                    frames += count
                    vo.write(video)
                    ao.write(audio)
                    kind = (
                        message_text("engine.unclassified")
                        if row[3] == 2
                        else message_text("engine.motion")
                        if row[3]
                        else "Regular"
                    )
                    events.append(
                        [
                            kind,
                            row[1],
                            row[2],
                            str(l),
                            str(r),
                            round(start / fps, 3),
                            round(frames / fps, 3),
                            row[4],
                            provenance_module.source(self.db, row[0], row[3]),
                        ]
                    )
                    chapters.extend(
                        [
                            "[CHAPTER]",
                            "TIMEBASE=1/1000",
                            f"START={round(1000 * start / fps)}",
                            f"END={round(1000 * frames / fps)}",
                            f"title={kind} {l:%H:%M:%S}",
                        ]
                    )
            info.write_text("\n".join(chapters) + "\n", encoding="utf8")
            why = reason56 or diagnostics_module.reason(self, b, e, repair)
            with idx.open("w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(
                    [
                        message_text("engine.type"),
                        message_text("clips.original_start"),
                        message_text("clips.original_end"),
                        message_text("clips.from_camera"),
                        message_text("clips.camera_end_time"),
                        message_text("engine.mp_start_s"),
                        message_text("engine.mp_end_s"),
                        message_text("clips.original_sha"),
                        message_text("engine.source"),
                        message_text("clips.reason_for_closing"),
                    ]
                )
                w.writerows([*event, why] for event in events)
            args = [self.ff, "-nostdin", "-v", "error", "-r", str(fps), "-f", "hevc", "-i", str(v)]
            sound = a.stat().st_size > 0
            if sound:
                args += ["-f", "alaw", "-ar", "8000", "-ac", "1", "-i", str(a)]
            args += [
                "-f",
                "ffmetadata",
                "-i",
                str(info),
                "-map",
                "0:v",
                "-map_chapters",
                "2" if sound else "1",
                "-c:v",
                "copy",
                "-tag:v",
                "hvc1",
            ]
            if sound:
                args += ["-map", "1:a", "-c:a", "aac", "-b:a", "32k"]
            run(args + ["-movflags", "+faststart", str(out)])
            require(
                out.stat().st_size > v.stat().st_size * 0.95, message_text("engine.incomplete_mp")
            )
            if repair:
                run(
                    [
                        self.ff,
                        "-nostdin",
                        "-v",
                        "error",
                        "-xerror",
                        "-i",
                        str(out),
                        "-f",
                        "null",
                        "-",
                    ]
                )
            hv, hc = sha(out), sha(idx)
            idx.rename(meta)
            try:
                out.rename(p)
            except Exception:
                meta.unlink()
                raise
            with self.db:
                self.db.execute(
                    "INSERT INTO video VALUES(?,?,?,?,?,?,?,0) ON CONFLICT(id) DO UPDATE SET hash=excluded.hash,csvhash=excluded.csvhash",
                    (id, str(b), str(e), self.minutes, str(rel), hv, hc),
                )
            if hasattr(self, "stage52"):
                self.stage52("mp4", e, why)
            return 1

    # Waits without ignoring cancellation applications.
    def delay(self, seconds):
        for _ in range(int(seconds * 5)):
            self.check()
            time.sleep(0.2)

    # Synchronizes the fragments of the requested interval.
    def sync(self, ip, usr, pw, start, until=None, only_index=False):
        for attempt in range(3):
            self.check()
            try:
                result = self._sync(ip, usr, pw, start, until, only_index)
                if attempt:
                    self.log(message_text("engine.camera_reconnected", after=" ") + self.address)
                return result
            except InterruptedError:
                raise
            except (
                SomethingIsWrongWithCamera,
                ConnectionError,
                TimeoutError,
                network.http.client.HTTPException,
                network.ET.ParseError,
            ) as exc:
                if attempt == 2:
                    raise ConnectionError(
                        message_text("engine.camera_offline_will_retry_next_cycle")
                    ) from exc
                sec = (3, 8)[attempt]
                self.log(message_text("engine.camera_offline_retrying_in_s", f"{sec}"))
                self.delay(sec)

    # Synchronizes the fragments of the requested interval.
    def _sync(self, ip, usr, pw, start, until=None, only_index=False):
        require(network.local(ip), message_text("engine.use_a_local_ipv_address"))
        config = ip

        # Gets the current status of the camera backup.
        def state(k):
            row = self.db.execute("SELECT v FROM state WHERE k=?", (k,)).fetchone()
            return row and row[0]

        known = state("device")

        # Locates the registered camera before downloading.
        def locate():
            nonlocal ip, known
            if getattr(self, "vpn46", False):
                current = config
                tag = network.identity(config, via=provenance_module.guard(config))
                require(
                    not known or known == tag,
                    message_text("engine.vpn_camera_does_not_match_the_profile"),
                )
            else:
                current, tag = network.resolve(config, known, state("lastip"), self.stop)
            if current != ip:
                self.log(message_text("engine.new_address", ip, current))
            ip = current
            known = tag
            self.address = ip

        remote = getattr(self, "remote42", None)
        if remote:
            known = remote[1]
        else:
            locate()
        tag = known

        # Start the camera session with the configured credentials.
        @contextlib.contextmanager
        def login():
            c = DVRIPCam(ip, user=usr, password=pw)
            try:
                if getattr(self, "vpn46", False):
                    c.via46 = provenance_module.guard(ip)
                c.connect(timeout=12)
                require(
                    c.login(), message_text("engine.camera_denied_access_check_the_local_account")
                )
                c.alive.cancel()
                yield c
            finally:
                c.close()
                if getattr(c, "socket", None):
                    c.socket.close()

        # Prepare the context of the active session.
        def session():
            return contextlib.nullcontext(remote[0]) if remote else login()

        with session() as c:
            now = D.now().replace(microsecond=0) if remote else c.get_time()
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO state VALUES(?,?)", ("device", tag))
                if not remote:
                    self.db.execute("INSERT OR REPLACE INTO state VALUES(?,?)", ("lastip", ip))
        end = min(until or now, now - T(minutes=2))
        require(
            start < end or getattr(self, "entire30", False),
            message_text("engine.check_the_start_date_and_camera_clock"),
        )
        self.log(
            (
                message_text("engine.cloudid_windows_time", after=" ")
                if remote
                else message_text("engine.camera_time", after=" ")
            )
            + message_text("engine.query_until", str(now), str(end))
        )
        data = {}
        with session() as c:
            # Gets the requested data from the camera backup.
            def fetch(b, e):
                self.check()
                if remote:
                    return c.fetch(b, e)
                return c.send(
                    1440,
                    {
                        "Name": "OPFileQuery",
                        "OPFileQuery": {
                            "BeginTime": str(b),
                            "EndTime": str(e),
                            "Channel": 0,
                            "Event": "*",
                            "Type": "h264",
                        },
                    },
                )

            if getattr(self, "entire30", False) and not getattr(self, "rolling", False):
                start = card_module.first(fetch, end)
                self.log(
                    message_text("engine.earliest_available_sd_recording", after=" ") + str(start)
                )
            for f in card_module.pages(fetch, start, end, self.check):
                data[f["FileName"]] = f
        imported = {
            b: (e, n) for b, e, n in self.db.execute("SELECT b,e,bytes FROM source WHERE m=2")
        }
        if imported and not only_index:
            for k, f in list(data.items()):
                prev = imported.get(f["BeginTime"])
                if prev:
                    require(
                        prev[1] == int(f["FileLength"], 16) * 1024
                        and abs((dt(prev[0]) - dt(f["EndTime"])).total_seconds()) <= 2,
                        message_text("engine.vms_and_sd_recordings_conflict_check_the", after=" ")
                        + f["BeginTime"],
                    )
                    del data[k]
        if getattr(self, "skip31", None):
            data = {
                k: f for k, f in data.items() if (f["BeginTime"], f["EndTime"]) not in self.skip31
            }
        if getattr(self, "only31", None):
            allowed = {(b, e, n) for b, e, n in self.only31}
            data = {
                k: f
                for k, f in data.items()
                if (f["BeginTime"], f["EndTime"], int(f["FileLength"], 16) * 1024) in allowed
            }
            require(
                len(data) == len(allowed),
                message_text("engine.selection_changed_or_was_overwritten_on_the"),
            )
        if data and not only_index:
            card_module.anchor(self, min(dt(r["BeginTime"]) for r in data.values()))
        expired = {
            r[0][8:] for r in self.db.execute("SELECT k FROM state WHERE k LIKE 'expired:%'")
        }
        data = sorted(
            [f for f in data.values() if f["BeginTime"][:10] not in expired],
            key=lambda f: f["BeginTime"],
        )
        self.log(
            message_text(
                "engine.clips_motion_events",
                f"{len(data)}",
                f"{sum(('[M]' in f['FileName'] for f in data))}",
            )
        )
        if not data:
            self.log(message_text("engine.no_complete_recordings_found"))
        else:
            self.log(
                message_text("engine.available", after=" ")
                + data[0]["BeginTime"]
                + " a "
                + data[-1]["EndTime"]
            )
        gaps = []
        if data:
            edge = dt(data[0]["EndTime"])
            for rec in data[1:]:
                begin = dt(rec["BeginTime"])
                if edge < begin:
                    gaps.append((str(edge), str(begin)))
                edge = max(edge, dt(rec["EndTime"]))
        self.gaps = gaps
        if not only_index:
            with self.db:
                self.db.execute("CREATE TABLE IF NOT EXISTS gaps(b TEXT,e TEXT,PRIMARY KEY(b,e))")
                if data:
                    self.db.execute(
                        "DELETE FROM gaps WHERE b>=? AND e<=?", (data[0]["BeginTime"], str(edge))
                    )
                self.db.executemany("INSERT OR IGNORE INTO gaps VALUES(?,?)", gaps)
        for l, r in gaps:
            self.log(message_text("coverage.gap_in_sd_card_index", after=" ") + l + " / " + r)
        if only_index:
            return data
        fallback = False

        # Download the select recording to the requested destination.
        def download(f, tmp):
            nonlocal fallback
            if remote and not fallback:
                try:
                    remote[0].get(f, tmp)
                except ConnectionError as ex:
                    self.check()
                    if not remote[2]:
                        raise ConnectionError(
                            str(ex)
                            + message_text(
                                "engine.cloudid_could_not_retrieve_the_video_use", before=" "
                            )
                        ) from ex
                    self.log(
                        str(ex)
                        + message_text(
                            "engine.switching_to_local_network_for_this_check", before=" "
                        )
                    )
                    locate()
                    require(
                        known == tag, message_text("engine.local_camera_does_not_match_the_cloudid")
                    )
                    fallback = True
                else:
                    self.current46 = "CloudID"
                    self.log(message_text("engine.cloudid_received", after=" ") + f["BeginTime"])
                    progress(done + tmp.stat().st_size, total)
                    return
            for attempt in range(3):
                self.check()
                try:
                    if attempt:
                        locate()
                    if remote:
                        require(known == tag, message_text("engine.local_identity_changed"))
                    with login() as c:
                        # Deliver data as a playback.
                        def stream(n):
                            with tmp.open("wb") as out:
                                while n:
                                    self.check()
                                    require(0 < n <= 4194304, message_text("engine.invalid_packet"))
                                    buf = c.receive_with_timeout(n)
                                    if not buf or len(buf) != n:
                                        raise IOError(message_text("engine.incomplete_transfer"))
                                    out.write(buf)
                                    progress(done + out.tell(), total)
                                    if out.tell() > int(f["FileLength"], 16) * 1024:
                                        raise IOError(message_text("engine.unexpected_size"))
                                    header = c.receive_with_timeout(20)
                                    if not header:
                                        raise IOError(message_text("engine.download_interrupted"))
                                    n = struct.unpack("<I", header[16:])[0]
                            return b""

                        c.get_file = stream
                        original = c.send

                        # Send the camera backup request and check the response.
                        def send(msg, body, **kw):
                            if (
                                msg == 1420
                                and body.get("OPPlayBack", {}).get("Action") == "DownloadStop"
                            ):
                                kw["wait_response"] = False
                            return original(msg, body, **kw)

                        c.send = send
                        if remote:
                            result = original(
                                1440,
                                {
                                    "Name": "OPFileQuery",
                                    "OPFileQuery": {
                                        "BeginTime": f["BeginTime"],
                                        "EndTime": f["EndTime"],
                                        "Channel": 0,
                                        "Event": "*",
                                        "Type": "h264",
                                    },
                                },
                            )
                            require(
                                any(
                                    all(x[k] == f[k] for k in ["FileName", "BeginTime", "EndTime"])
                                    and int(x["FileLength"], 16) == int(f["FileLength"], 16)
                                    for x in result.get("OPFileQuery", [])
                                ),
                                message_text("engine.local_index_does_not_match_cloudid"),
                            )
                            self.log(
                                message_text("engine.local_network_clip_verified_against_cloudid")
                            )
                        route46 = provenance_module.route(ip)
                        c.download_file(f["BeginTime"], f["EndTime"], f["FileName"], os.devnull)
                        self.current46 = (
                            "VPN"
                            if getattr(self, "vpn46", False)
                            else route46[0]
                            if route46 == provenance_module.route(ip)
                            else message_text("engine.unverified_ip")
                        )
                        if tmp.stat().st_size != int(f["FileLength"], 16) * 1024:
                            raise IOError(message_text("engine.incomplete_clip"))
                        if attempt:
                            with self.db:
                                self.db.execute(
                                    "INSERT OR REPLACE INTO state VALUES(?,?)", ("lastip", ip)
                                )
                            self.log(
                                message_text(
                                    "engine.camera_reconnected_clip_received_and_size_verified"
                                )
                            )
                        return
                except (InterruptedError, ValueError):
                    raise
                except Exception:
                    if attempt == 2:
                        raise ConnectionError(message_text("engine.download_lost"))
                    self.log(
                        message_text("engine.connection_interrupted_retrying_clip", after=" ")
                        + f["BeginTime"]
                    )
                    self.delay(2**attempt)

        self.collecting30 = True
        count = 0
        progress = getattr(self, "progress", lambda *args: None)
        pending = {
            f["FileName"]: int(f["FileLength"], 16) * 1024
            for f in data
            if not self.db.execute(
                "SELECT 1 FROM source WHERE id=?", (key(tag + f["FileName"]),)
            ).fetchone()
        }
        latest35 = dt(data[-1]["EndTime"]) if data else None
        cap = getattr(self, "batch31", 0) * 1000000
        if cap:
            used = 0
            for pos, f in enumerate(data):
                n = pending.get(f["FileName"], 0)
                if used + n > cap:
                    require(used, message_text("engine.the_first_clip_exceeds_the_mb_limit"))
                    data = data[:pos]
                    self.log(message_text("engine.limit_reached_for_this_check_the_rest"))
                    break
                used += n
            pending = {
                f["FileName"]: pending[f["FileName"]] for f in data if f["FileName"] in pending
            }
        parallel = getattr(self, "parallel47", None)
        tail47 = dt(data[-1]["EndTime"]) if data else None
        if parallel:
            data = parallel.reserve(data, pending, tag)
        total = sum(pending.values())
        done = 0
        if hasattr(progress, "plan36"):
            from trisbackup.backup.estimates import remaining

            rows36 = [
                (f["BeginTime"], f["EndTime"], pending[f["FileName"]])
                for f in data
                if f["FileName"] in pending
            ]
            counts36 = remaining(rows36, self.minutes, getattr(self, "size31", 0))
            idx36 = 0
            progress.plan36(counts36[0], total)
        progress(0, total)
        first = next((f for f in data if f["FileName"] in pending), None)
        if first:
            self.log(
                message_text("engine.sd_priority_oldest_pending", after=" ") + first["BeginTime"]
            )
        started = time.monotonic()
        last = None
        for f in data:
            b, e = dt(f["BeginTime"]), dt(f["EndTime"])
            if (
                last
                and b != last
                and f["FileName"] in pending
                and not (parallel and parallel.queue)
            ):
                self.log(
                    (message_text("cycle.gap") if b > last else message_text("cycle.overlap"))
                    + f" · {last} / {b}"
                )
            last = e
            if f["FileName"] in pending and hasattr(progress, "clip54"):
                progress.clip54(f["BeginTime"], f["EndTime"], "[M]" in f["FileName"])
            count += self.add(
                key(tag + f["FileName"]),
                b,
                e,
                "[M]" in f["FileName"],
                int(f["FileLength"], 16) * 1024,
                lambda p: download(f, p),
            )
            done += pending.get(f["FileName"], 0)
            progress(done, total)
            if f["FileName"] in pending and hasattr(progress, "left36"):
                idx36 += 1
                progress.left36(counts36[idx36])
            if (
                not (parallel and parallel.queue)
                and hasattr(self, "ready")
                and count
                and done < total
                and (time.monotonic() - started > 20 or count == 1)
                and f["FileName"] in pending
            ):
                if self.render(False, b - T(days=1)):
                    self.ready()
                started = time.monotonic()
        self.collecting30 = False
        if parallel:
            parallel.commit()
        self.last_downloaded = tail47 if parallel else last
        if latest35 and until is None and end - latest35 > T(minutes=12):
            self.log(message_text("engine.no_new_recordings_since", after=" ") + str(latest35))
        self.log(message_text("engine.downloaded_count", str(count), str(len(data) - count)))
        self.render(
            until is not None and until <= end,
            None if not getattr(self, "rolling", False) else start - T(days=1),
        )
        return now

    # Apply local boundaries while respecting protected archives.
    def maintain(self, days, cap, now, eligible=None, preview=False):
        # Expand only all calendar days for which there is a complete, verified export.
        if not days and not cap:
            return
        items = {}
        for id, b, e, m, h, size in self.db.execute("SELECT * FROM source"):
            items.setdefault(b[:10], []).append((self.raw / (id + ".h26x"), h))
        protected = {x[0] for x in self.db.execute("select substr(b,1,10) from incident51")}
        for day, last in self.db.execute("SELECT substr(b,1,10),max(e) FROM source GROUP BY 1"):
            if not self.db.execute(
                "SELECT 1 FROM video WHERE minutes=? AND e=?", (self.minutes, last)
            ).fetchone():
                protected.add(day)
        exports = set()
        for id, b, e, m, path, h, hc, keep in self.db.execute("SELECT * FROM video"):
            if keep:
                protected.add(b[:10])
            if m == self.minutes:
                exports.add(b[:10])
            p = self.root / path
            items.setdefault(b[:10], []).extend([(p, h), (p.with_suffix(".csv"), hc)])
        used = sum(p.stat().st_size for files in items.values() for p, _ in files if p.is_file())
        for day, files in sorted(items.items()):
            if day in protected or day not in exports or day >= str(now.date()):
                continue
            if not (
                (days and dt(day) + T(days=1) <= now - T(days=days)) or (cap and used > cap * 10**9)
            ):
                continue
            if eligible is not None and day not in eligible:
                self.log(
                    message_text("engine.keeping_this_day_because_no_backup_was", after=" ") + day
                )
                continue
            if not all(
                re.fullmatch(
                    r"(?:Originals/[a-f0-9]{64}\.h26x|Videos/[0-9]+min/[0-9-]+/[0-9]{6}_[0-9]{6}_[a-f0-9]{8}\.(?:mp4|csv))",
                    p.relative_to(self.root).as_posix(),
                )
                and p.resolve().is_relative_to(self.root)
                and p.is_file()
                and sha(p) == h
                for p, h in files
            ):
                self.log(message_text("engine.kept_after_manual_changes", after=" ") + day)
                continue
            self.check()
            if preview:
                self.log(
                    message_text("engine.local_recordings_would_be_deleted_for", after=" ") + day
                )
                used -= sum(p.stat().st_size for p, h in files)
                continue
            with self.db:
                self.db.execute(
                    "DELETE FROM state WHERE k IN (SELECT 'origin46:'||id FROM source WHERE substr(b,1,10)=?)",
                    (day,),
                )
                self.db.execute("DELETE FROM source WHERE substr(b,1,10)=?", (day,))
                self.db.execute("DELETE FROM video WHERE substr(b,1,10)=?", (day,))
                self.db.execute("INSERT OR IGNORE INTO state VALUES(?,?)", ("expired:" + day, "1"))
            for p, h in files:
                used -= p.stat().st_size
                p.unlink()
            self.log(message_text("engine.removed_from_local_backup", after=" ") + day)
        if cap and used > cap * 10**9:
            self.log(message_text("engine.limit_exceeded_some_days_are_protected_or"))
