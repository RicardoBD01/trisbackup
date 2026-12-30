# Persist per-account retry times across application restarts.


import contextlib
import sqlite3
import time
from datetime import datetime

from trisbackup.messages import message_text


# Points out that an operation should continue later.
class Deferred(RuntimeError):
    # Initialize this object's state and dependencies.
    def __init__(self, message, minimum=0):
        super().__init__(message)
        self.minimum = minimum


# Stores the next attempt per account.
class Agenda:
    # Initialize this object's state and dependencies.
    def __init__(self, base):
        self.file = base / "retries.sqlite"

    # Open the connection with the set up resource.
    @contextlib.contextmanager
    def connect(self):
        with contextlib.closing(sqlite3.connect(self.file, timeout=10)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS retry(account TEXT PRIMARY KEY,attempt INTEGER,due REAL)"
            )
            yield db

    # Check the reattempts of the scheduled accounts.
    def all(self):
        if not self.file.exists():
            return {}
        with self.connect() as db:
            return {a: (i, t) for a, i, t in db.execute("SELECT * FROM retry")}

    # Do the next attempt after a wait.
    def defer(self, a, e, log):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT attempt FROM retry WHERE account=?", (a["id"],)).fetchone()
            i = 1 if not row else row[0] + 1
            delay = max(getattr(e, "minimum", 0), min(3600, 60 * 2 ** min(i - 1, 6)))
            due = time.time() + delay
            db.execute("INSERT OR REPLACE INTO retry VALUES(?,?,?)", (a["id"], i, due))
        log(
            message_text(
                "retries.retry_from",
                f"{a['alias']}",
                f"{i}",
                f"{datetime.fromtimestamp(due):%d/%m %H:%M:%S}",
                f"{e}",
            )
        )
        return due

    # Clean up data from scheduled reattempts that are no longer matching.
    def clear(self, aid):
        with self.connect() as db:
            db.execute("DELETE FROM retry WHERE account=?", (aid,))

    # Check the reattempts of the scheduled accounts.
    def next(self, active):
        queued = self.all()
        return min((queued[a["id"]][1] for a, cs in active if a["id"] in queued), default=None)


# Classifies the faults that allow another attempt.
def retryable(e):
    return isinstance(e, Deferred) or (
        isinstance(e, RuntimeError) and str(e).startswith("rclone · ")
    )
