# Reconcile remote objects with the local recording index.
from trisbackup.backup import provenance as provenance_module
from trisbackup.messages import message_text

"""Índice de reproducción independiente del catálogo que controla borrados."""
import csv
import hashlib
import io
import json
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime as D
from datetime import timedelta as T
from pathlib import Path

from trisbackup.backup.engine import dt, require, sha
from trisbackup.cloud.destinations import FOLDER
from trisbackup.cloud.origin import label

PAT = re.compile(
    r"([a-f0-9]{32})/(?:("
    + FOLDER
    + r")/)?([A-Za-z0-9_-]+)_([a-f0-9]{8})/(\d{4}-\d\d-\d\d)/(\d{6})_(\d+)min_([0-9a-f]{16})\.mp4"
)


# Determines the storage path of the backup catalog.
def folder(base, ac):
    require(re.fullmatch("[a-f0-9]{32}", ac["id"]), message_text("catalog.invalid_account"))
    return base / "library" / ac["id"]


# Replace the file only after complete writing.
def atomic(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    data = json.dumps(data, ensure_ascii=False)
    with tempfile.NamedTemporaryFile(
        dir=path.parent,
        prefix=path.name + ".",
        suffix=".tmp",
        mode="w",
        encoding="utf8",
        delete=False,
    ) as f:
        tmp = Path(f.name)
        f.write(data)
    # Windows can block the replacement at once while another process reads.
    for delay in (0, 0.025, 0.05, 0.1, 0.2, 0.4, 0.8, 1.6):
        if delay:
            time.sleep(delay)
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if delay == 1.6:
                raise


# Read the data required by the backup catalog.
def read(path):
    if not path.is_file():
        return {}
    try:
        obj = json.loads(path.read_text(encoding="utf8"))
        return obj if isinstance(obj, dict) else {}
    except (ValueError, OSError):
        return {}


# Reacts the metadata from remote copies.
def filemeta(k, v):
    return dict(
        path=k,
        rid=v["ID"],
        size=v["Size"],
        modified=v["ModTime"],
        hashes=v.get("Hashes", {}),
        sha=v.get("Hashes", {}).get("sha256", ""),
    )


# Check the necessary conditions for the backup catalog.
def check(remote, f):
    v = remote.stat(f["path"])
    require(
        v.get("ID") == f["rid"] and v["Size"] == f["size"] and v["ModTime"] == f["modified"],
        message_text("catalog.backup_changed_refresh_the_library"),
    )


# Read an interval of bytes from remote copies.
def raw(remote, f, start, n):
    require(
        0 <= start < f["size"] and 0 < n <= f["size"] - start,
        message_text("catalog.incorrect_range"),
    )
    data = remote._run(
        "cat",
        remote.remote + "/" + f["path"],
        "--offset",
        str(start),
        "--count",
        str(n),
        "--retries",
        "1",
        binary=True,
    )
    require(len(data) == n, message_text("catalog.partial_download_incomplete"))
    return data


# Contrasts event index with video.
def validate_csv(data, m):
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    begin = D.strptime(m[5] + m[6], "%Y-%m-%d%H%M%S")
    end = begin
    last = 0.0
    moves = 0
    for row in rows:
        b, e = (
            dt(row[message_text("clips.from_camera")]),
            dt(row[message_text("clips.camera_end_time")]),
        )
        l, r = (
            float(row[message_text("engine.mp_start_s")]),
            float(row[message_text("engine.mp_end_s")]),
        )
        if not last and b.replace(microsecond=0) == begin:
            begin = end = b
        if not (b == end and b < e and abs(l - last) < 0.05 and l < r <= 172800):
            raise ValueError(message_text("catalog.invalid_interval"))
        last = r
        end = e
        moves += int(row[message_text("engine.type")] == message_text("engine.motion"))
    if not begin < end <= begin + T(days=2):
        raise ValueError(message_text("catalog.empty_index"))
    return str(begin), str(end), moves


# Restrengthen local catalog from remote inventory.
def rebuild(base, remote, note=lambda x: None):
    ac = remote.ac
    dest = folder(base, ac)
    old = read(dest / "index.json")
    remote.remote = message_text("authorization.account_trisbackup")
    inv = remote.inventory()
    capacity = json.loads(remote.call("about", "cuenta:", "--json"))
    previous = {x["files"][0]["path"]: x for x in old.get("entries", [])}
    missing = []
    jobs = []
    updated = []
    for k, f in inv.items():
        m = PAT.fullmatch(k)
        if not m:
            continue
        ck = k[:-4] + ".csv"
        if (
            not f.get("ID")
            or not f["Size"]
            or ck not in inv
            or not inv[ck].get("ID")
            or not 0 < inv[ck]["Size"] <= 8388608
        ):
            missing.append(k)
            continue
        files = [filemeta(k, f), filemeta(ck, inv[ck])]
        prev = previous.get(k)
        if prev and prev["files"] == files:
            p = dest / (prev["csvsha"] + ".csv")
            if p.is_file() and sha(p) == prev["csvsha"]:
                updated.append(prev)
                continue
        jobs.append((files, m))
    for k in inv:
        if k.endswith(".csv") and PAT.fullmatch(k[:-4] + ".mp4") and k[:-4] + ".mp4" not in inv:
            missing.append(k)

    # Reforms the saved status of the backup catalog.
    def load(pair):
        files, m = pair
        f = files[1]
        note(message_text("catalog.index", after=" ") + m[5] + " · " + m[6])
        data = raw(remote, f, 0, f["size"])
        digest = hashlib.sha256(data).hexdigest()
        dest.mkdir(parents=True, exist_ok=True)
        p = dest / (digest + ".csv")
        with tempfile.TemporaryDirectory(dir=dest) as tmp:
            q = Path(tmp) / "index.csv"
            q.write_bytes(data)
            if f["sha"]:
                require(digest == f["sha"], message_text("catalog.csv_differs_from_the_cloud_copy"))
            else:
                algo, sig = remote.signature(q)
                require(
                    sig == f["hashes"].get(algo),
                    message_text("catalog.index_differs_from_the_cloud_copy"),
                )
            try:
                b, e, moves = validate_csv(data, m)
            except (ValueError, UnicodeError, KeyError, csv.Error, TypeError):
                return None
            if not p.exists() or sha(p) != digest:
                q.replace(p)
        return dict(
            files=files,
            b=b,
            e=e,
            moves=moves,
            csvsha=digest,
            group=m[1] + "/" + (m[2] or "") + "/" + m[3] + "_" + m[4] + "/" + m[7],
            name=m[3].replace("_", " "),
            scope=m[2] or "",
            mins=int(m[7]),
        )

    with ThreadPoolExecutor(2) as pool:
        for (files, _), x in zip(jobs, pool.map(load, jobs)):
            if x:
                updated.append(x)
            else:
                missing.append(files[0]["path"])
    updated.sort(key=lambda x: (x["group"], x["b"]))
    ob = dict(
        entries=updated,
        missing=missing,
        total=capacity.get("total"),
        free=capacity.get("free"),
        used=capacity.get("used"),
        app=sum(v["Size"] for v in inv.values()),
        when=str(D.now())[:19],
    )
    require(not remote.stop(), message_text("catalog.operation_stopped"))
    atomic(dest / "index.json", ob)
    return ob


# Emits verified backups of profiles.
def records(base, accounts, cams=()):
    profiles = {c["id"][:8]: c["name"] for c in cams}
    result = []
    for a in accounts:
        root = folder(base, a)
        idx = read(root / "index.json")
        names = {}
        seen = set()
        for x in idx.get("entries", []):
            # The old indexes group by folder and duration. The profile sufix remains stable.
            m = PAT.fullmatch(x["files"][0]["path"])
            if not m:
                continue
            ident = m[4]
            k = a["id"] + "/" + ident + "/camera"
            if k not in names:
                title = profiles.get(ident, x["name"])
                n = title
                number = 1
                while n in seen:
                    number += 1
                    n = title + " (" + str(number) + ")"
                seen.add(n)
                names[k] = n
            p = root / (x["csvsha"] + ".csv")
            if not p.is_file() or sha(p) != x["csvsha"]:
                continue
            result.append(
                dict(
                    source46=provenance_module.from_csv(p),
                    aid=a["id"],
                    camera=names[k],
                    name=names[k],
                    profile32=ident,
                    origin=label(a),
                    b=dt(x["b"]),
                    e=dt(x["e"]),
                    csv=p,
                    group=k,
                    p=None,
                    scope=x["scope"],
                    ob=dict(files=x["files"], size=sum(f["size"] for f in x["files"])),
                    moves=x["moves"],
                    mins=x["mins"],
                )
            )
            from trisbackup.ui import diagnostics as diagnostics_module

            result[-1]["why52"] = diagnostics_module.explain(result[-1])
    return result
