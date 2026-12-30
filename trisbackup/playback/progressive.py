# Start playback before the full recording has downloaded.

import http.server
import json
import os
import re
import secrets
import select
import shutil
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import win32crypt

from trisbackup.backup.engine import key, require
from trisbackup.cloud.accounts import CloudAccount
from trisbackup.cloud.catalog import PAT, atomic, read
from trisbackup.messages import message_text
from trisbackup.playback.adaptive import Window
from trisbackup.playback.reading import Reader

M = 1024 * 1024


# Stores playback blocks with space limit.
class Cache:
    # Initialize this object's state and dependencies.
    def __init__(self, base):
        self.root = base / "cache"
        self.root.mkdir(exist_ok=True, parents=True)
        self.pref = base / "player.json"
        self.lock = threading.RLock()
        self.limit = read(self.pref).get("mb", 512)
        self.trim()

    # Picking up the files that belong to the cache.
    def paths(self):
        return [
            p
            for p in self.root.glob("*.part")
            if re.fullmatch("[0-9a-f]{64}.part", p.name) and not p.is_symlink()
        ]

    # Convert data volume to legible units.
    def size(self):
        with self.lock:
            return sum(p.stat().st_size for p in self.paths())

    # Withdraw old blocks to respect the limit.
    def trim(self, reserve=0, clear=False):
        with self.lock:
            files = sorted((p.stat().st_mtime_ns, p.stat().st_size, p) for p in self.paths())
            total = sum(s for _, s, p in files) + reserve
            for _, n, p in files:
                if not clear and total <= self.limit * M:
                    break
                p.unlink(missing_ok=True)
                total -= n

    # Apply the new value of progressive playback.
    def set(self, mb):
        require(isinstance(mb, int) and 0 <= mb <= 102400, message_text("progressive.enter_to_mib"))
        with self.lock:
            self.limit = mb
            atomic(self.pref, dict(mb=mb))
            self.trim()

    # Gets requested data from progressive playback.
    def get(self, k):
        with self.lock:
            p = self.root / (k + ".part")
            if not p.is_file() or p.is_symlink():
                return
            try:
                b = win32crypt.CryptUnprotectData(p.read_bytes(), k.encode(), None, None, 1)[1]
                os.utime(p, None)
                return b
            except Exception:
                p.unlink(missing_ok=True)

    # Keep the data in the register of progressive playback.
    def put(self, k, data):
        with self.lock:
            if not self.limit:
                return
            buf = win32crypt.CryptProtectData(data, None, k.encode(), None, None, 1)
            if len(buf) > self.limit * M or shutil.disk_usage(self.root).free < len(buf) + 32 * M:
                return
            self.trim(len(buf))
            with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as f:
                tmp = Path(f.name)
                f.write(buf)
            tmp.replace(self.root / (k + ".part"))


# Preserves the direction of the playback flow.
class URL(str):
    # Keep an address at an extension request.
    def with_suffix(self, ext):
        if ext != ".csv":
            raise ValueError()
        return self.csv


# Expand the blocks from a recording to the player.
class Video:
    # Initialize this object's state and dependencies.
    def __init__(self, host, v, client):
        self.host = host
        self.v = v
        self.remote = client
        self.meta = f = v["ob"]["files"][0]
        self.n = f["size"]
        self.bytes = self.hits = 0
        self.locks = [threading.Lock() for i in range(8)]
        self.identity = key(
            json.dumps(
                [v["aid"], f["path"], f["rid"], f["modified"], f["size"], f["hashes"]],
                sort_keys=True,
            )
        )
        self.recent = None
        self.checked = 0
        self.openlock = threading.Lock()
        self.ahead = threading.Lock()
        self.io = threading.Lock()
        self.retries = 0
        self.ahead_data = {}
        self.seq = False
        self.window = Window(self)
        self.reader = Reader(self)
        self.onedrive = getattr(client, "ac", {}).get("provider") == "onedrive"

    # Identifies the authorized origin of the data.
    def source(self, start, size):
        buf = self.reader.recover(lambda: self.reader.read(start, size))
        if self.reader.speed:
            self.window.sample(self.reader.speed)
        return buf

    # Check the conditions necessary for progressive playback.
    def verify(self):
        return self.reader.recover(self.reader.validate)

    # about what part of the play's in memory.
    def buffered(self):
        blocks = set(self.ahead_data)
        if self.recent:
            blocks.add(self.recent[0])
        for i in list(self.reader.history):
            if (self.host.cache.root / (key(self.identity + "|" + str(i)) + ".part")).is_file():
                blocks.add(i)
        return blocks

    # Prepare the blocks that will be required next.
    def warm(self):
        with self.openlock:
            if time.monotonic() - self.checked < 120 and self.checked:
                return
            if self.onedrive or self.reader.google:
                self.verify()
                count = min(3, (self.n + M - 1) // M)
                blocks = {}
                for i in range(count):
                    data = self.ahead_data.get(i) or self.host.cache.get(
                        key(self.identity + "|" + str(i))
                    )
                    if data and len(data) == min(M, self.n - i * M):
                        blocks[i] = data
                        self.hits += 1
                if len(blocks) < count:
                    start = next(i for i in range(count) if i not in blocks)
                    buf = self.source(start * M, min(self.n, count * M) - start * M)
                    self.bytes += len(buf)
                    for i in range(start, count):
                        if i in blocks:
                            continue
                        blocks[i] = buf[(i - start) * M : (i - start + 1) * M]
                        try:
                            self.host.cache.put(key(self.identity + "|" + str(i)), blocks[i])
                        except OSError:
                            pass
                self.ahead_data = blocks
                self.recent = (0, blocks[0])
                self.reader.history.update(blocks)
                self.checked = time.monotonic()
                self.seq = True
                return
            k = key(self.identity + "|0")
            with ThreadPoolExecutor(1) as pool:
                verify = pool.submit(self.verify)
                data = self.host.cache.get(k)
                size = min(self.n, M)
                fresh = not data or len(data) != size
                if fresh:
                    data = self.source(0, size)
                verify.result()
            self.checked = time.monotonic()
            if fresh:
                self.bytes += len(data)
                try:
                    self.host.cache.put(k, data)
                except OSError:
                    pass
            else:
                self.hits += 1
            self.reader.history.add(0)
            self.recent = (0, data)

    # Prepare the blocks that will be required next.
    def anticipate(self, n):
        if not self.host.cache.limit or n * M >= self.n or not self.ahead.acquire(False):
            return

        # Read the data required by progressive playback.
        def read():
            try:
                self.part(n)
            except Exception:
                pass
            finally:
                self.ahead.release()

        threading.Thread(target=read, daemon=True).start()

    # Gets a cache or supplier block.
    def part(self, n):
        with self.locks[n % 8]:
            if self.host.stop.is_set():
                raise InterruptedError()
            recent = self.recent
            if recent and recent[0] == n:
                self.hits += 1
                return recent[1]
            start = n * M
            size = min(M, self.n - start)
            k = key(self.identity + "|" + str(n))
            data = self.ahead_data.get(n) or self.host.cache.get(k)
            if data is not None and len(data) == size:
                self.hits += 1
            else:
                with self.io:
                    data = self.ahead_data.get(n) or self.host.cache.get(k)
                    if data is not None and len(data) == size:
                        self.hits += 1
                    else:
                        if time.monotonic() - self.checked > 180:
                            self.verify()
                            self.checked = time.monotonic()
                        length = min(
                            self.n - start,
                            self.window.blocks(self.host.cache.limit) * M if self.seq else M,
                        )
                        chunk = self.source(start, length)
                        self.bytes += len(chunk)
                        ahead = {}
                        for off in range(0, length, M):
                            idx = n + off // M
                            part = chunk[off : off + M]
                            ahead[idx] = part
                            self.reader.history.add(idx)
                            if not self.host.stop.is_set():
                                try:
                                    self.host.cache.put(key(self.identity + "|" + str(idx)), part)
                                except OSError:
                                    pass
                        self.ahead_data = ahead
                        data = ahead[n]
            self.reader.history.add(n)
            self.recent = (n, data)
            return data


# Attends to local decoder reading requests.
class Handler(http.server.BaseHTTPRequestHandler):
    # Manages messages from local video server.
    def log_message(self, *args):
        pass

    # Responds to requests for reading at intervals.
    def do_HEAD(self):
        self.respond(False)

    # Responds to requests for reading at intervals.
    def do_GET(self):
        self.respond(True)

    # Responds to requests for reading at intervals.
    def respond(self, body):
        host = self.server.owner
        v = host.paths.get(self.path)
        if not v or self.headers.get("Host") != host.address:
            return self.send_error(404)
        h = self.headers.get("Range")
        start = 0
        end = v.n - 1
        if h:
            m = re.fullmatch("bytes=([0-9]{1,16})-([0-9]{0,16})", h)
            if not m:
                return self.send_error(416)
            start = int(m[1])
            end = min(end, int(m[2] or end))
            if start > end:
                return self.send_error(416)
        self.send_response(206 if h else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if h:
            self.send_header("Content-Range", f"bytes {start}-{end}/{v.n}")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        if not body:
            return
        try:
            self.connection.settimeout(45)
            while start <= end and not host.stop.is_set():
                if select.select([self.connection], [], [], 0)[0]:
                    break
                part = v.part(start // M)
                a = start % M
                data = part[a : a + min(end - start + 1, M)]
                if not data:
                    break
                self.wfile.write(data)
                start += len(data)
                if start <= end and start % M == 0 and start + M <= end:
                    if start >= 2 * M:
                        v.seq = True
                    v.anticipate(start // M + 1)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, InterruptedError):
            pass
        except Exception:
            host.notice(message_text("progressive.read_interrupted_check_the_account_or_refresh"))


# Serves video fragments to local player.
class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    # Manages messages from local video server.
    def handle_error(self, *args):
        pass


# Prepare and close the progressive playback flow.
class Player:
    # Initialize this object's state and dependencies.
    def __init__(self, view, base=None, notice=lambda x: None):
        self.view = view
        self.cache = Cache(base or view.base)
        self.notice = notice
        self.paths = {}
        self.videos = {}
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.http = Server(("127.0.0.1", 0), Handler)
        self.http.owner = self
        self.address = "127.0.0.1:" + str(self.http.server_port)
        threading.Thread(target=self.http.serve_forever, args=(0.15,), daemon=True).start()

    # Prepare data and resources for progressive playback.
    def prepare(self, v):
        f = v["ob"]["files"][0]
        require(
            PAT.fullmatch(f["path"]) and v["csv"].is_file(),
            message_text("progressive.invalid_input"),
        )
        k = (v["aid"], f["path"], f["rid"], f["modified"], f["size"], v["csv"])
        with self.lock:
            video = self.videos.get(k)
            if not video:
                (a,) = [a for a in self.view.accounts if a["id"] == v["aid"]]
                client = CloudAccount(self.view.base, a, self.view.rc, self.stop.is_set)
                client.remote = message_text("authorization.account_trisbackup")
                video = Video(self, v, client)
                path = "/" + secrets.token_urlsafe(24) + ".mp4"
                video.url = URL("http://" + self.address + path)
                video.url.csv = v["csv"]
                video.url.video = video
                self.paths[path] = video
                self.videos[k] = video
            self.hot = [video] + [x for x in getattr(self, "hot", []) if x != video][:5]
            for other in self.videos.values():
                if other not in self.hot:
                    other.recent = None
                    other.ahead_data = {}
        video.warm()
        return video

    # Frees the active resources of progressive playback.
    def close(self):
        self.stop.set()
        self.http.shutdown()
        self.http.server_close()
