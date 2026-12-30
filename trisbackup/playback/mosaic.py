# Arrange concurrent video views.
import time

from trisbackup.messages import message_text
from trisbackup.playback.buffer import progress, ranges


# Gets the current status of camera mosaic.
def status(v, x):
    if not x.get("ob"):
        return message_text("mosaic.local_on_disk"), True
    obj = getattr(x.get("p"), "video", None)
    if not obj:
        return message_text("mosaic.preparing"), False
    now = time.monotonic()
    if now - getattr(obj, "pane_stamp", -10) > 0.8:
        obj.pane_spans = ranges(obj.buffered(), obj.n)
        obj.pane_stamp = now
    frac = ((v.zero - x["b"]).total_seconds() + v.pos) / max(1, (x["e"] - x["b"]).total_seconds())
    pct = progress(obj.pane_spans, obj.n, frac, obj.window.blocks(obj.host.cache.limit))[0]
    ok = obj.reader.online
    return (
        message_text("mosaic.online") if ok else message_text("mosaic.reconnecting")
    ) + message_text("mosaic.buffer", f"{pct}", before="  "), ok


# Refreshes today's data from on-screen camera mosaic.
def draw(v, c, w, h):
    panes = [v.current] + v.others
    cols = min(2, len(panes))
    rows = 2 if len(panes) > 2 else 1
    cw = w / cols
    ch = h / rows
    for i, x in enumerate(panes):
        if not x:
            continue
        left = i % cols * cw
        top = i // cols * ch
        pic = v.tiles.get(i) if i else v.pic
        if pic:
            c.create_image(left + cw / 2, top + ch / 2, image=pic)
        name = x.get("camera", x["name"]) + "   /   " + x["origin"]
        limit = max(10, int((cw - 40) / 8))
        if len(name) > limit:
            name = name[: limit // 2] + "…" + name[-limit // 2 :]
        label, ok = status(v, x)
        if i < len(getattr(v, "lanes", [])) and v.lanes[i].lost:
            label = message_text("mosaic.waiting_reconnecting")
            ok = False
            c.create_rectangle(
                left + cw / 2 - 85,
                top + ch / 2 - 15,
                left + cw / 2 + 85,
                top + ch / 2 + 15,
                fill="#0c2334",
                outline="",
            )
            c.create_text(
                left + cw / 2,
                top + ch / 2,
                text=message_text("mosaic.video_stalled")
                if pic
                else message_text("mosaic.waiting_for_video"),
                fill="#ffc077",
                font=("Segoe UI Semibold", 10),
            )
        c.create_rectangle(
            left + 4, top + 4, left + cw - 4, top + 46, fill="#0c2334", outline="", tags="pane"
        )
        c.create_text(
            left + 13,
            top + 15,
            text=str(i + 1) + "   " + name,
            anchor="w",
            fill="white",
            font=("Segoe UI Semibold", 9),
        )
        c.create_text(
            left + 13,
            top + 34,
            text="●   " + label,
            anchor="w",
            fill="#76e7c8" if ok else "#ffc077",
            font=("Segoe UI", 9),
            tags="connection",
        )
