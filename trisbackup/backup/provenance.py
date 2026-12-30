# Associate recording fragments with their source and local path.


import csv
import ctypes as C
import ipaddress
import re
import socket

from trisbackup.messages import message_text

VPN = message_text("provenance.vpn_only_private_ip")
UNKNOWN = message_text("provenance.unknown")
LABELS = {
    "VPN",
    message_text("provenance.local_network"),
    message_text("provenance.routed_ip"),
    message_text("engine.unverified_ip"),
    "CloudID",
    message_text("engine.vms"),
    message_text("provenance.mixed"),
    UNKNOWN,
}


# Determines the network path used by the device.
def route(ip):
    try:
        addr = ipaddress.IPv4Address(ip)
        api = C.windll.iphlpapi
        row = (C.c_uint32 * 14)()
        if api.GetBestRoute(int.from_bytes(addr.packed, "little"), 0, row):
            return (message_text("engine.unverified_ip"), 0)
        # MIBňIFÀROW2 starts with LUID, index, GUID and two WCHAR) 257).
        buf = C.create_string_buffer(4096)
        C.c_uint32.from_buffer(buf, 8).value = row[4]
        if api.GetIfEntry2(buf):
            return (message_text("engine.unverified_ip"), 0)
        alias = C.wstring_at(C.addressof(buf) + 28, 257).split("\0")[0]
        desc = C.wstring_at(C.addressof(buf) + 542, 257).split("\0")[0]
        kind = C.c_uint32.from_buffer(buf, 1128).value
        return classify(alias, desc, kind, row[5]), row[4]
    except (ValueError, AttributeError, OSError):
        return (message_text("engine.unverified_ip"), 0)


# Classifies the origin of the images.
def classify(alias, desc, kind, route_type):
    if re.search(r"\b(tailscale|wireguard|wintun|openvpn|tap-windows|zerotier|vpn)\b", desc, re.I):
        return "VPN"
    if route_type == 3 and kind in (6, 71):
        return message_text("provenance.local_network")
    return message_text("provenance.routed_ip")


# Check the access conditions before continuing.
def guard(ip):
    label, index = route(ip)
    if label != "VPN" or not index:
        raise ConnectionError(message_text("provenance.no_recognized_vpn_route_to_the_camera"))
    return index


# Identifies the authorized origin of the data.
def source(db, key, m):
    if m == 2:
        return message_text("engine.vms")
    record = db.execute("SELECT v FROM state WHERE k=?", ("origin46:" + key,)).fetchone()
    return record[0] if record and record[0] in LABELS else UNKNOWN


# Reforms the source of the index data.
def from_csv(path):
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            labels = {
                r.get(message_text("engine.source"))
                or (
                    message_text("engine.vms")
                    if r.get(message_text("engine.type")) == message_text("engine.unclassified")
                    else UNKNOWN
                )
                for r in csv.DictReader(f)
            }
        if not labels or not labels.issubset(LABELS):
            return UNKNOWN
        if len(labels) == 1:
            return next(iter(labels))
        if (
            UNKNOWN in labels
            and len(labels) == 2
            and message_text("provenance.mixed") not in labels
        ):
            return message_text("provenance.partial_source")
        return message_text("provenance.mixed")
    except (ValueError, TypeError, OSError, csv.Error):
        return UNKNOWN


# Connecting to the chosen network interface.
def bind_interface(sock, index):
    if index <= 0:
        raise ConnectionError(message_text("provenance.vpn_interface_unavailable"))
    sock.setsockopt(socket.IPPROTO_IP, 31, index.to_bytes(4, "big"))
