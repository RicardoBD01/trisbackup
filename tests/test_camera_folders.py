# Verify that camera-level cleanup cannot cross an account, directory or profile boundary.
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from tests.test_maintenance import Fake
from trisbackup.cloud import catalog
from trisbackup.cloud.maintenance import CameraFolder, candidates, remove
from trisbackup.ui.administration import confirm
from trisbackup.ui.library import camera_groups, usage


# Build a catalog entry with synthetic remote file identities.
def entry(directory, number):
    path = directory + f"/2026-10-01/{number:06d}_60min_{number:016x}"
    files = [
        dict(path=path + ext, rid=path + ext, size=32, modified="date", hashes={}, sha="")
        for ext in (".mp4", ".csv")
    ]
    return dict(files=files, name="Gate", b="2026-10-01 01:00:00", moves=0, mins=60)


# Share one directory name across accounts and camera names across multiple profiles.
def exercise(base, provider):
    account = dict(id="a" * 32, provider=provider, alias="unit")
    directory = account["id"] + "/Garden/Gate_bbbbbbbb"
    selected = [entry(directory, n) for n in range(21)]
    others = [
        entry(directory.replace("Garden", "Archive"), 22),
        entry(directory.replace("bbbbbbbb", "bbbbbbbc"), 23),
    ]
    records = selected + others
    index = catalog.folder(base, account) / "index.json"
    catalog.atomic(index, dict(entries=records, app=len(records) * 64))
    videos = [dict(aid=account["id"], camera="Gate", b=datetime.now(), ob=item) for item in records]
    groups = camera_groups(videos + videos[:1] + [dict(videos[0], aid="foreign")], [account["id"]])
    assert len(groups) == 2
    first = groups[account["id"], "bbbbbbbb"]
    assert len(first) == 2 and usage(first[directory]) == 21 * 64
    scope = CameraFolder(
        account["id"],
        "bbbbbbbb",
        "Gate",
        directory,
        frozenset(item["files"][0]["path"] for item in selected),
    )
    items = scope.items(base, account)
    assert len(items) == 21
    remote = Fake(account, [f for ob in records for f in ob["files"]])
    for bad in [items[:20], candidates(base, account), items + items[:1]]:
        try:
            remove(base, remote, bad, [], Mock(), scope)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid selection accepted")
    extra = entry(directory, 90)["files"][0]["path"]
    remote.objects[extra] = {"Size": 32}
    try:
        remove(base, remote, items, [], Mock(), scope)
    except ValueError:
        pass
    else:
        raise AssertionError("Stale inventory accepted")
    assert not remote.calls
    del remote.objects[extra]
    remote.objects[directory + "/notes.txt"] = {"Size": 7}
    assert remove(base, remote, items, [], Mock(), scope) == 21
    assert len(remote.calls) == 42
    assert len(remote.objects) == 5 and directory + "/notes.txt" in remote.objects
    assert catalog.read(index)["entries"] == others


if __name__ == "__main__":
    for service in ("drive", "onedrive"):
        with tempfile.TemporaryDirectory() as temp:
            exercise(Path(temp), service)
    with patch(
        "trisbackup.ui.administration.askstring", side_effect=[None, "DELETE 20", "DELETE 21"]
    ):
        assert not confirm(None, "DELETE 21", "Gate")
        assert not confirm(None, "DELETE 21", "Gate")
        assert confirm(None, "DELETE 21", "Gate")
