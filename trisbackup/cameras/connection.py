# Check camera reachability and track reconnections.
import queue
import sqlite3
import threading
import time
from pathlib import Path

from trisbackup.backup import provenance as provenance_module
from trisbackup.cameras import access as access_module
from trisbackup.cameras import identity as identity_module
from trisbackup.cameras import network
from trisbackup.messages import message_text

ONLINE = message_text("connection.connected")
OFFLINE = message_text("connection.offline")
WAIT = message_text("connection.checking")


# Check the availability of the set up camera.
def probe(key, retry=False):
    cid, ip, folder = key
    known = None
    db = Path(folder) / "history.sqlite"
    if db.is_file():
        try:
            with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=1) as conn:
                state = dict(conn.execute("select k,v from state where k in ('device','lastip')"))
            conn.close()
            known = state.get("device")
            if known:
                ip = state.get("lastip") or ip
        except sqlite3.Error:
            return message_text("connection.to_verify")
    try:
        if retry and known:
            _, tag = network.resolve(key[1], known, ip)
        else:
            tag = network.identity(ip, 3)
        if not known:
            return message_text("connection.unverified")
        return ONLINE if tag == known else message_text("connection.another_camera")
    except Exception:
        return OFFLINE


# Check availability without blocking the interface.
class Monitor:
    # Initialize this object's state and dependencies.
    def __init__(self):
        self.jobs = queue.Queue()
        self.active = set()
        self.retry = set()
        self.cache = {}

    # Generates a stable key to identify the element.
    def key(self, c):
        return (c["id"], c["ip"], c["dir"])

    # Prepare the label that identifies the selection.
    def label(self, c):
        if not c["direct"]:
            return message_text("connection.local_folder")
        if c.get("link41") == provenance_module.VPN:
            return (
                message_text("connection.vpn_route")
                if provenance_module.route(c["ip"])[0] == "VPN"
                else message_text("connection.no_vpn_route")
            )
        if c.get("link41") == access_module.REMOTE:
            return message_text("connection.vms_folder")
        if c.get("link41") == identity_module.DIRECT:
            return message_text("connection.cloudid_view_log")
        value, stamp = self.cache.get(self.key(c), (WAIT, 0))

        if c.get("link41") == identity_module.MIX:
            return "IP · " + (value if time.monotonic() - stamp < 60 else WAIT)
        return value if time.monotonic() - stamp < 60 else WAIT

    # Attends to the regular upgrade of the connection with the camera.
    def tick(self, cams, force=False):
        keys = {
            self.key(c)
            for c in cams
            if c["direct"]
            and c.get("link41")
            not in (access_module.REMOTE, identity_module.DIRECT, provenance_module.VPN)
        }
        while not self.jobs.empty():
            k, value = self.jobs.get()
            self.active.discard(k)
            if k in keys:
                self.cache[k] = value, time.monotonic()

        # Executs the operation of the connection with the camera and communicates its result.
        def run(k, retry):
            try:
                result = probe(k, True) if retry else probe(k)
            except Exception:
                result = OFFLINE
            self.jobs.put((k, result))

        self.retry.intersection_update(keys)
        for k in sorted(keys, key=lambda key: key not in self.retry):
            if k in self.active or len(self.active) >= 4:
                continue
            if (
                k not in self.retry
                and not force
                and k in self.cache
                and time.monotonic() - self.cache[k][1] < 45
            ):
                continue
            self.active.add(k)
            if force:
                self.cache.pop(k, None)
            retry = k in self.retry
            self.retry.discard(k)
            threading.Thread(target=run, args=(k, retry), daemon=True).start()


# Explain the last connection result.
def tip(cams, monitor, mode, busy, cycle, task, stopping, flow):
    idle = message_text("connection.no_transfers")
    offline = [c["name"] for c in cams if monitor.label(c) == OFFLINE]
    if busy and stopping:
        return message_text("connection.pausing_backup")
    if busy and cycle:
        return (
            message_text("connection.check_in_progress", after=" ")
            + (flow.stage or message_text("connection.checking_backup"))[:54]
        )
    if busy and task != message_text("connection.automatic_backup_on"):
        return message_text("connection.in_progress", after=" ") + task[:60]
    if flow.pending or (busy and flow.state != "waiting"):
        return message_text("connection.starting_backup", after=" ") + idle
    if not cams:
        return idle + message_text("connection.add_a_camera", before=" ")
    if busy and flow.deadline:
        left = flow.deadline - time.monotonic()
        when = time.strftime("%H:%M:%S", time.localtime(time.time() + left))
        detail = (
            message_text("connection.next_check", after=" ") + when
            if left > 0
            else message_text("connection.preparing_check")
        )
    elif busy:
        detail = message_text("connection.awaiting_review")
    else:
        detail = (
            message_text("connection.manual_mode")
            if mode == message_text("connection.manual")
            else message_text("connection.backup_paused")
        )
    if offline:
        detail += "\n" + (
            offline[0][:24] + message_text("connection.offline_b0d9c8", before=" ")
            if len(offline) == 1
            else message_text("connection.offline_cameras", f"{len(offline)}")
        )
    elif flow.issue:
        detail += message_text("connection.review_backup_alerts", before="\n")
    return idle + " · " + detail
