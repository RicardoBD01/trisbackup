# Present coverage and notification diagnostics.

import csv
import hashlib
import json
import re
from datetime import datetime as D
from pathlib import Path

from trisbackup.messages import message_text

ACTION = message_text("diagnostics.needs_attention")
DONE = message_text("diagnostics.resolved")
INFO = message_text("diagnostics.information")


# Explaining the cause of the video's closure.
def reason(j, b, e, repair):
    if repair:
        return message_text("diagnostics.recover_a_damaged_or_overlapping_clip")
    if getattr(j, "size31", 0):
        return message_text("diagnostics.split_by_size")
    if (e - b).total_seconds() >= j.minutes * 60 - 1:
        return ""
    if b.date() != e.date():
        return message_text("diagnostics.new_day")
    if getattr(j, "only31", None):
        return message_text("diagnostics.end_of_selected_batch")
    if j.db.execute("select 1 from incident51 where b=?", (str(e),)).fetchone():
        return message_text("diagnostics.problem_with_the_next_clip")
    nxt = j.db.execute("select min(b) from source where b>=?", (str(e),)).fetchone()[0]
    if nxt and D.fromisoformat(nxt).date() != b.date():
        return message_text("diagnostics.new_day")
    if nxt and D.fromisoformat(nxt) > e:
        return message_text("diagnostics.gap_between_recordings")
    if getattr(j, "closing52", False) and not nxt:
        return message_text("diagnostics.end_of_selected_range")
    return message_text("diagnostics.boundary_between_recording_groups")


# Summarize the status of the history incidents to show to the user.
def explain(x):
    b, e = x.get("b"), x.get("e")
    if not (b and e and x.get("mins")):
        return ""
    try:
        with Path(x["csv"]).open(encoding="utf-8-sig", newline="") as f:
            why = next(csv.DictReader(f), {}).get(message_text("clips.reason_for_closing"), "")
    except (OSError, KeyError, ValueError, TypeError, csv.Error):
        why = ""
    if (e - b).total_seconds() >= int(x["mins"]) * 60 - 1 and not why:
        return ""
    if not why:
        why = (
            message_text("diagnostics.new_day")
            if b.date() != e.date()
            else message_text("diagnostics.reason_unavailable_for_this_earlier_backup")
        )
    return why[:110]


# Summarize the relevant information about the incident of the record.
def brief(text):
    return re.sub(r"\b([0-9a-f]{8})[0-9a-f]{56}\.h26x\b", r"\1….h26x", str(text), flags=re.I)


# Gets the access identifier for the request.
def token(event):
    return hashlib.sha256(json.dumps(event, ensure_ascii=False).encode()).hexdigest()


# Check if the user has already reviewed the incident.
def marked(base):
    try:
        return set(json.loads((base / "resolved.json").read_text(encoding="utf8")))
    except (ValueError, OSError, TypeError):
        return set()


# Alterates the select option of the history incidents.
def toggle(base, event):
    selected = marked(base)
    selected.symmetric_difference_update({token(event)})
    tmp = base / "resolved.tmp"
    tmp.write_text(json.dumps(sorted(selected)), encoding="utf8")
    tmp.replace(base / "resolved.json")


# Refreshes the status of registered cycles.
class History(list):
    # Initialize this object's state and dependencies.
    def __init__(self):
        super().__init__()
        self.gaps = {}


# Gather the registered cycles for the record.
def cycles(base):
    from collections import deque

    out = History()
    try:
        with (base / "cycles.jsonl").open(encoding="utf-8-sig", errors="replace") as f:
            for line in deque(f, 2000):
                try:
                    rec = json.loads(line)
                    problems = rec.get("errors", [])
                    if problems and all(
                        isinstance(x, str)
                        and x.startswith(
                            (
                                message_text("coverage.gap", after=" "),
                                message_text("coverage.gap_in_sd_card_index", after=" "),
                            )
                        )
                        for x in problems
                    ):
                        out.gaps[rec["fin"]] = problems[0].split(" · ", 1)[-1]
                    if rec.get("origin") in (
                        message_text("synchronization.automatic"),
                        message_text("connection.manual"),
                    ) and not rec.get("errors"):
                        out.append((rec["inicio"], rec.get("detail", "")))
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue
    except OSError:
        pass
    return out


# Select a complete localized sentence so the verb agrees with the alert count.
def attention_caption(count):
    if count == 1:
        return message_text("workspace.one_alert", count)
    return message_text("workspace.many_alerts", count)


# Recovery can reclassify a damaged clip or an overlap without changing its start time.
def matches_reason(original, current):
    if current == original:
        return True
    if current == message_text("recover_clips.clocks_match"):
        return original in (message_text("cycle.overlap"), message_text("engine.truncated_file"))
    return current == message_text("clips.alternate_take") and original in (
        message_text("cycle.overlap"),
        message_text("recover_clips.clocks_match"),
    )


# Reconcile saved alerts only when one recorded source matches the camera and timestamp.
def incident_status(text, issues):
    camera, marker, payload = text.partition(message_text("diagnostics.issue", before=" ", after=" "))
    if not marker:
        return None
    fields = payload.split(" · ", 3)
    if len(fields) != 4:
        return None
    start, original, _, _ = fields
    rows = [r for r in issues.get(camera, ()) if r[0] and r[1] == start]
    if len(rows) != 1 or not matches_reason(original, rows[0][3]):
        return ACTION, message_text("diagnostics.view_details")
    status = rows[0][4]
    resolved = (
        message_text("incidents.recovered"),
        message_text("incidents.covered"),
        message_text("incidents.validated"),
    )
    return (DONE if status in resolved else ACTION), status


# Resolve a historical notice against the current incident snapshot.
def state(event, marked, history, issues):
    t, k, text = event
    if token(event) in marked:
        return DONE, message_text("diagnostics.marked_as_resolved")
    if message_text("diagnostics.issues_during_sync") in text:
        for end, span in getattr(history, "gaps", {}).items():
            try:
                if 0 <= (D.fromisoformat(t) - D.fromisoformat(end)).total_seconds() <= 2:
                    return INFO, message_text("diagnostics.gap_on_sd_card", after=" ") + span
            except (TypeError, ValueError):
                pass
    if text.startswith(message_text("diagnostics.overlap", after=" ")):
        # Older overlap reports omit the camera. The second timestamp starts the clip.
        _, separator, start = text.partition(" / ")
        hits = [
            r for rows in issues.values() for r in rows if separator and r[0] and r[1] == start
        ]
        if (
            len(hits) == 1
            and matches_reason(message_text("cycle.overlap"), hits[0][3])
            and hits[0][4] in (message_text("incidents.covered"), message_text("incidents.recovered"))
        ):
            return DONE, message_text("diagnostics.interval_already_covered")
    if k == message_text("profiles.connection_d70cf0") and text == message_text(
        "diagnostics.camera_connection_restored"
    ):
        return DONE, message_text("diagnostics.camera_connected")
    if k == message_text("activity.coverage"):
        return INFO, message_text("diagnostics.sd_card_history")
    if k not in (
        message_text("accounts.error"),
        message_text("activity.issue"),
        message_text("center.storage"),
        message_text("profiles.connection_d70cf0"),
    ):
        return INFO, ""
    if k == message_text("activity.issue") and any(
        " · " + s + " · " in text
        for s in (
            message_text("incidents.recovered"),
            message_text("incidents.covered"),
            message_text("incidents.validated"),
        )
    ):
        return DONE, message_text("diagnostics.original_file_check_complete")
    if k in (message_text("activity.issue"), message_text("accounts.error")):
        result = incident_status(text, issues)
        if result is not None:
            return result
    for name, rows in issues.items():
        if " · " + name + " · " not in " · " + text + " · ":
            continue
        for ident, b, e, reason, status, detail in rows:
            if not ident:
                continue
            if ident in text or (b in text and reason in text):
                return (
                    (DONE, status)
                    if status
                    in (
                        message_text("incidents.recovered"),
                        message_text("incidents.covered"),
                        message_text("incidents.validated"),
                    )
                    else (ACTION, status)
                )
        if message_text("engine.truncated_file") in text:
            hits = [x for x in rows if x[3] == message_text("engine.truncated_file") and x[1] <= t]
            if (
                len(hits) == 1
                and hits[0][4] == message_text("incidents.recovered")
                and hits[0][1] <= t
                and any(start > t and name + " → " in d for start, d in history)
            ):
                return DONE, message_text("diagnostics.clip_recovered_and_verified_on_the_next")
        if any(
            s in text.lower()
            for s in (
                message_text("connection.offline_b0d9c8"),
                "permission denied",
                message_text("diagnostics.another_process_is_using"),
                message_text("diagnostics.catalog_unavailable"),
            )
        ):
            if any(start > t and name + " → " in d for start, d in history):
                return DONE, message_text("diagnostics.next_sync_succeeded_for", after=" ") + name
    return ACTION, message_text("diagnostics.view_details")


# Reg up the logs that fulfill the filter.
def list54(events, marks, history, issues):
    # From the newest to the oldest. Keep all messages in your history.
    latest = {}
    for event in events:
        t, kind, text = event
        status, note = state(event, marks, history, issues)
        if (
            kind in (message_text("accounts.error"), message_text("activity.issue"))
            and message_text("diagnostics.issue", before=" ", after=" ") in text
            and message_text("diagnostics.quarantined", before=" ", after=" ") in text
        ):
            if text in latest and status == ACTION:
                status, note = (
                    INFO,
                    message_text("diagnostics.same_issue_as_the_alert_on", after=" ")
                    + latest[text],
                )
            else:
                latest.setdefault(text, t)
        yield event, status, note
