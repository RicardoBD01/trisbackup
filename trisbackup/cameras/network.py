# Locate compatible devices on the local network.
import hashlib
import http.client
import ipaddress
import socket
import time
import uuid
import xml.etree.ElementTree as ET

from trisbackup.messages import message_text


# Check if the address belongs to the local level.
def local(ip):
    a = ipaddress.IPv4Address(ip)
    return any(
        a in ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    )


# Check the camera's identity to confirm the address.
def identity(ip, timeout=4, via=0):
    if not local(ip):
        raise ValueError(message_text("network.a_local_address_is_required"))
    conn = http.client.HTTPConnection(ip, 8899, timeout=timeout)
    try:
        if via:
            from trisbackup.backup.provenance import bind_interface

            # Creates the necessary resources for the local network.
            def create(addr, timeout, source_address=None):
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                try:
                    bind_interface(sock, via)
                    sock.settimeout(timeout)
                    sock.connect(addr)
                    return sock
                except BaseException:
                    sock.close()
                    raise

            conn._create_connection = create
        action = "http://www.onvif.org/ver10/device/wsdl/GetDeviceInformation"
        conn.request(
            "POST",
            "/onvif/device_service",
            b'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:tds="http://www.onvif.org/ver10/device/wsdl"><s:Body><tds:GetDeviceInformation/></s:Body></s:Envelope>',
            {"Content-Type": "application/soap+xml; charset=utf-8; action=" + action},
        )
        serial = ET.fromstring(conn.getresponse().read(131072)).findtext(".//{*}SerialNumber")
        if not serial:
            raise ValueError(message_text("network.camera_did_not_return_its_onvif_id"))
        return hashlib.sha256(serial.encode()).hexdigest()
    finally:
        conn.close()


# Identifies accessible cameras on local network.
def discover(stop=lambda: False):
    # WS - Discovery of ONVIF transmittors, limited to local link.
    import select

    addresses = {
        a[4][0]
        for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        if local(a[4][0])
    }
    socks = []
    found = set()
    token = "uuid:" + str(uuid.uuid4())
    msg = f"""<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:a="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" xmlns:t="http://www.onvif.org/ver10/network/wsdl"><s:Header><a:MessageID>{token}</a:MessageID><a:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</a:To><a:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</a:Action></s:Header><s:Body><d:Probe><d:Types>t:NetworkVideoTransmitter</d:Types></d:Probe></s:Body></s:Envelope>""".encode()
    try:
        for ip in addresses:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.bind((ip, 0))
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
                s.sendto(msg, ("239.255.255.250", 3702))
                socks.append(s)
            except OSError:
                s.close()
        end = time.monotonic() + 2
        while socks and time.monotonic() < end and not stop():
            for s in select.select(socks, [], [], 0.15)[0]:
                try:
                    raw, (ip, _) = s.recvfrom(32768)
                    if local(ip) and b"ProbeMatch" in raw and token.encode() in raw:
                        found.add(ip)
                except OSError:
                    pass
    finally:
        for s in socks:
            s.close()
    return sorted(found)[:16]


# Looking for an address that matches the registered camera.
def resolve(config, known, last=None, stop=lambda: False):
    tried = set()
    for ip in dict.fromkeys([last, config]):
        if not ip:
            continue
        tried.add(ip)
        try:
            tag = identity(ip)
        except (OSError, http.client.HTTPException, ET.ParseError, ValueError):
            if not known:
                raise
            continue
        if not known or tag == known:
            return ip, tag
    if known:
        for ip in discover(stop):
            if stop():
                raise InterruptedError()
            if ip in tried:
                continue
            try:
                if identity(ip, 2) == known:
                    return ip, known
            except (OSError, http.client.HTTPException, ET.ParseError, ValueError):
                pass
    raise ConnectionError(message_text("network.saved_camera_unavailable_check_the_network_or"))
