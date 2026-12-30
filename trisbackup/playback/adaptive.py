# Adjust buffering to measured playback conditions.

import random
import threading
import time
from email.utils import parsedate_to_datetime

from trisbackup.messages import message_text

M = 1048576


# Adjust advance reading to the available speed.
class Window:
    # Initialize this object's state and dependencies.
    def __init__(self, v):
        self.mean = None
        self.rate = (
            v.n / max(1, (v.v["e"] - v.v["b"]).total_seconds())
            if "e" in v.v and "b" in v.v
            else 65536
        )

    # Record a velocity measure.
    def sample(self, speed):
        self.mean = speed if self.mean is None else 0.55 * speed + 0.45 * self.mean

    # Calculates the number of blocks to be booked.
    def blocks(self, limit):
        s = self.mean
        # Loan the waiting time of a complete range at slow links.
        n = (
            8
            if s is None
            else 1
            if s < 2 * self.rate or s < M / 3
            else 2
            if s < M
            else 4
            if s < 2 * M
            else 8
        )
        return min(n, max(1, limit // 2)) if limit else n


# Reacts the waiting time indicated by the supplier.
def retry_after(value):
    if value.isdigit():
        return int(value)
    try:
        return max(0, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, TypeError, OverflowError):
        return 0


# Calculates the wait between consecutive attempts.
def backoff(count, minimum):
    return max(minimum, random.uniform(0.7, 1.2) * 2 ** min(count - 1, 4))


# Control the waiting time before retrying.
class Cooldown:
    # Initialize this object's state and dependencies.
    def __init__(self):
        self.lock = threading.Lock()
        self.until = {}

    # Do the next attempt after a wait.
    def defer(self, key, delay):
        with self.lock:
            self.until[key] = max(self.until.get(key, 0), time.monotonic() + delay)

    # Expects an answer while respecting the cancellation.
    def wait(self, key, stop):
        while True:
            with self.lock:
                left = self.until.get(key, 0) - time.monotonic()
            if left <= 0:
                return
            if left > 300:
                raise InterruptedError(message_text("adaptive.delay_requested_by_google_drive"))
            if stop.wait(left):
                raise InterruptedError()


cooldown = Cooldown()


# Believes the following reading needs.
def predict(previous, target, clip):
    if not previous or previous[:-1] != target[:-1] or not clip:
        return
    delta = target[-1] - previous[-1]
    if not 0 < abs(delta) <= 60:
        return
    t = target[-1] + delta
    if clip["l"] <= t < clip["r"]:
        return target[:-1] + (t,)
