# Navigate recorded intervals and motion events.

from datetime import datetime


# Identifies recordings that belong to the same camera.
def series(items, active):
    return sorted(
        (
            v
            for v in items
            if v["name"] == active["name"]
            and v["origin"] == active["origin"]
            and v.get("aid") == active.get("aid")
            and v.get("group") == active.get("group")
        ),
        key=lambda v: v["b"],
    )


# Search the adjacent block in the select direction.
def adjacent(items, active):
    return next((v for v in series(items, active) if v["b"] == active["e"]), None)


# Locates movements at the intervals of the index.
def events(items, active, read):
    # Keep file boundaries. Two adjacent alarms can belong to different MP4.
    for v in series(items, active):
        if not v.get("moves", 1):
            continue
        if "rows" not in v:
            v["rows"] = read(v.get("csv") or v["p"])
        for b, e, l, r, alarm in v["rows"]:
            if alarm and v["b"] <= b < e <= v["e"]:
                yield b, e, v


# Locates movements at the intervals of the index.
def next_motion(items, active, when, read):
    return next(((max(b, when), e, v) for b, e, v in events(items, active, read) if e > when), None)


# Deletes the requested section inside the video.
def portion(when):
    return (when - datetime.combine(when.date(), datetime.min.time())).total_seconds()


# Group copies by camera and account for library.
def group_cards(items, choice=""):
    # Grouping by name into the account. Between accounts require a series with the same camera folder.
    groups = {}
    known = {}
    for v in items:
        if choice and v["origin"] != choice:
            continue
        name = v.get("camera", v["name"])
        ident = (v["origin"], name)
        groups.setdefault(ident, []).append(v)
        if v["ob"]:
            known.setdefault(ident, set()).add(v["group"].split("/")[-2])
    result = {}
    links = {}
    for ident, vs in groups.items():
        ids = known.get(ident, set())
        peers = [p for p in result if p[1] == ident[1] and links[p] & ids]
        owner = peers[0] if peers else ident
        result.setdefault(owner, []).extend(vs)
        links.setdefault(owner, set()).update(ids)
        for peer in peers[1:]:
            result[owner].extend(result.pop(peer))
            links[owner].update(links.pop(peer))
    return result


# Group copies by camera and account for library.
def latest_by_series(vs):
    by = {}
    for v in sorted(vs, key=lambda v: (v["e"], v["b"]), reverse=True):
        by.setdefault(v["name"], v)
    return by


# Order the videos without duplicating the duration of the overlapping shots.
def timeline(items, preferred=None):

    groups = {}
    for v in items:
        groups.setdefault((v.get("aid"), v.get("origin"), v.get("group"), v["name"]), []).append(v)
    result = []
    for vs in groups.values():
        edge = None
        for v in sorted(vs, key=lambda x: (x["b"], -(x["e"] - x["b"]).total_seconds())):
            if edge is None or v["e"] > edge or v is preferred:
                result.append(v)
                edge = max(edge or v["e"], v["e"])
    return result
