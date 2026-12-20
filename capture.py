"""
capture.py  (Member A)

Sniffs this laptop's traffic with Scapy, maps each packet to the process that
owns the connection (psutil), aggregates packets into flow rows every `window`
seconds and writes them through store.insert_flows(). DNS answers go to
store.set_domain().

Run standalone (needs admin / root, and Npcap on Windows):
    python capture.py
If store.py is not available yet, the flow rows are printed instead.
"""
import ipaddress
import socket
import threading
import time
from collections import defaultdict, deque

import psutil
from scapy.all import sniff, conf, IP, IPv6, TCP, UDP, ICMP, DNS

try:
    import store  # Member C's module
except ImportError:  # not pulled yet: fall back to printing
    store = None

conf.sniff_promisc = False  # we only need this laptop's own traffic

CACHE_TTL = 120  # seconds to remember a connection owner after it closes
DEBUG_FLUSHES = 60

_lock = threading.Lock()
_conn_lock = threading.RLock()
_stop = threading.Event()
_conn_cache = {}  # (proto, local_port, remote_ip, remote_port) -> (pid, last_seen)
_port_pid_cache = {}  # (proto, local_port) -> (pid, last_seen)
_pid_names = {}    # pid -> process name
_local_ips = set()
_dns_buffer = []
_unresolved_history = deque(maxlen=DEBUG_FLUSHES)

_capture_running = False
_capture_started = None
_capture_error = None
_capture_iface = None
_last_packet_ts = None
_packets_total = 0
_last_rate_total = 0
_last_rate_ts = None


def _new_counter():
    return {"bytes_up": 0, "bytes_down": 0, "packets": 0}


_window = defaultdict(_new_counter)  # (proto, local_port, dst_ip, dst_port) -> counters


# ---------------------------------------------------------------- process mapping
def _name_of(pid):
    if pid not in _pid_names:
        try:
            _pid_names[pid] = psutil.Process(pid).name()
        except psutil.AccessDenied:
            _pid_names[pid] = "System" if pid == 4 else "System (protected)"
        except psutil.NoSuchProcess:
            _pid_names[pid] = "Process ended"
    return _pid_names[pid]


def _normalise_ip(address):
    return str(address).split("%", 1)[0]


def _address_parts(address):
    if not address:
        return None, None
    try:
        host = address.ip if hasattr(address, "ip") else address[0]
        port = address.port if hasattr(address, "port") else address[1]
        return _normalise_ip(host), int(port)
    except (AttributeError, IndexError, TypeError, ValueError):
        return None, None


def _expire_connection_cache(now):
    expired = [
        key for key, value in _conn_cache.items()
        if now - value[1] > CACHE_TTL
    ]
    for key in expired:
        _conn_cache.pop(key, None)


def _refresh_connection_cache(connections=None):
    """Remember process owners for active connections and recently closed ports."""
    if connections is None:
        try:
            connections = psutil.net_connections(kind="inet")
        except psutil.AccessDenied:
            return False

    now = time.time()
    with _conn_lock:
        for connection in connections:
            if not connection.laddr or connection.pid is None or connection.pid <= 0:
                continue
            if connection.type == socket.SOCK_STREAM:
                proto = "TCP"
            elif connection.type == socket.SOCK_DGRAM:
                proto = "UDP"
            else:
                continue

            _, local_port = _address_parts(connection.laddr)
            if local_port is None:
                continue
            pid = int(connection.pid)
            port_key = (proto, local_port)
            previous = _port_pid_cache.get(port_key)
            if previous and previous[0] != pid:
                for key in [
                    key for key in _conn_cache
                    if key[:2] == port_key
                ]:
                    _conn_cache.pop(key, None)

            # Keep the last owner record so a missing connection snapshot does
            # not evict it; lookups still enforce the 120-second freshness window.
            _port_pid_cache[port_key] = (pid, now)
            remote_ip, remote_port = _address_parts(connection.raddr)
            if remote_ip is not None and remote_port is not None:
                _conn_cache[
                    (proto, local_port, remote_ip, remote_port)
                ] = (pid, now)

        _expire_connection_cache(now)
    return True


def get_process_for_port(local_port, proto, remote_ip=None, remote_port=None):
    """Return (pid, process_name), preferring a complete connection match."""
    now = time.time()
    pid = 0
    with _conn_lock:
        if remote_ip is not None and remote_port is not None:
            key = (proto, local_port, _normalise_ip(remote_ip), remote_port)
            hit = _conn_cache.get(key)
            if hit and now - hit[1] <= CACHE_TTL:
                pid = hit[0]
        if not pid:
            hit = _port_pid_cache.get((proto, local_port))
            if hit and now - hit[1] <= CACHE_TTL:
                pid = hit[0]
    if not pid:
        return 0, "unknown"
    return pid, _name_of(pid)


def _refresh_local_ips():
    global _local_ips
    ips = set()
    for addrs in psutil.net_if_addrs().values():
        for a in addrs:
            if a.family in (socket.AF_INET, socket.AF_INET6):
                ips.add(_normalise_ip(a.address))
    _local_ips = ips


def _refresher():
    """Refreshes active connection owners while retaining recent closed connections."""
    n = 0
    while not _stop.is_set():
        _refresh_connection_cache()
        n += 1
        if n % 60 == 0:
            _refresh_local_ips()
        _stop.wait(0.5)


# ---------------------------------------------------------------- packet handling
def _packet_timestamp(pkt):
    try:
        return float(pkt.time)
    except (AttributeError, TypeError, ValueError):
        return time.time()


def handle_dns(pkt, ts=None):
    """Record queried names and associate A/AAAA answers with their domains."""
    dns = pkt.getlayer(DNS)
    if dns is None or not dns.qd or not dns.qd.qname:
        return
    qname = dns.qd.qname
    domain = (qname.decode(errors="replace") if isinstance(qname, bytes)
              else str(qname)).rstrip(".")
    if not domain:
        return

    if dns.qr == 0:
        transport = pkt.getlayer(UDP) or pkt.getlayer(TCP)
        if (transport is not None
                and 53 in (transport.sport, transport.dport)
                and 5353 not in (transport.sport, transport.dport)):
            with _lock:
                _dns_buffer.append((_packet_timestamp(pkt) if ts is None else ts, domain))
        return

    if store is None or not dns.ancount:
        return
    for i in range(dns.ancount):
        rr = dns.an[i]
        if rr.type in (1, 28):  # A, AAAA
            store.set_domain(str(rr.rdata), domain)


def _icmpv6_layer(pkt):
    """Find an ICMPv6 layer, including packets behind IPv6 extension headers."""
    ipv6 = pkt.getlayer(IPv6)
    layer = getattr(ipv6, "payload", None)
    while layer is not None and layer.__class__.__name__ != "NoPayload":
        if layer.__class__.__name__.startswith("ICMPv6") and hasattr(layer, "type"):
            return layer
        layer = getattr(layer, "payload", None)
    return None


def _remote_is_unsupported(address):
    try:
        remote = ipaddress.ip_address(_normalise_ip(address))
    except ValueError:
        return True
    return remote.is_loopback or remote.is_multicast or remote.is_link_local


def _on_packet(pkt):
    global _last_packet_ts, _packets_total
    packet_ts = _packet_timestamp(pkt)
    with _lock:
        _packets_total += 1
        _last_packet_ts = packet_ts

    ip = pkt.getlayer(IP) or pkt.getlayer(IPv6)
    if ip is None:
        return
    if isinstance(ip, IP) and getattr(ip, "proto", None) == 1:
        icmp = pkt.getlayer(ICMP)
        if icmp is None or icmp.type not in (0, 3, 8, 11):
            return
        proto, l4 = "ICMP", None
    elif isinstance(ip, IPv6):
        icmpv6 = _icmpv6_layer(pkt)
        if icmpv6 is not None:
            if icmpv6.type not in (1, 3, 128, 129):
                return
            proto, l4 = "ICMP", None
        elif pkt.haslayer(TCP):
            proto, l4 = "TCP", pkt[TCP]
        elif pkt.haslayer(UDP):
            proto, l4 = "UDP", pkt[UDP]
        else:
            return
    elif pkt.haslayer(TCP):
        proto, l4 = "TCP", pkt[TCP]
    elif pkt.haslayer(UDP):
        proto, l4 = "UDP", pkt[UDP]
    else:
        return

    if proto in ("TCP", "UDP") and pkt.haslayer(DNS):
        handle_dns(pkt, packet_ts)

    if _normalise_ip(ip.src) in _local_ips:
        direction = "up"
        local_port = l4.sport if l4 else 0
        remote_ip = ip.dst
        remote_port = l4.dport if l4 else 0
    elif _normalise_ip(ip.dst) in _local_ips:
        direction = "down"
        local_port = l4.dport if l4 else 0
        remote_ip = ip.src
        remote_port = l4.sport if l4 else 0
    else:
        return
    if _remote_is_unsupported(remote_ip):
        return

    key = (proto, local_port, remote_ip, remote_port)  # the app is resolved at flush time
    with _lock:
        agg = _window[key]
        agg["bytes_up" if direction == "up" else "bytes_down"] += len(pkt)
        agg["packets"] += 1


# ---------------------------------------------------------------- flushing
def _emit(rows):
    if store is not None:
        store.insert_flows(rows)
    else:
        for r in rows:
            print(r)


def _flush(window):
    global _window, _dns_buffer, _last_rate_total, _last_rate_ts
    now = time.time()
    with _lock:
        data, _window = _window, defaultdict(_new_counter)
        dns_rows, _dns_buffer = _dns_buffer, []
        packet_total = _packets_total
        last_packet_ts = _last_packet_ts
        running = _capture_running
        started = _capture_started
        capture_error = _capture_error
        iface = _capture_iface
        rate_elapsed = now - (_last_rate_ts if _last_rate_ts is not None else now)
        packets_per_second = (
            (packet_total - _last_rate_total) / rate_elapsed
            if rate_elapsed > 0 else 0.0
        )
        _last_rate_total = packet_total
        _last_rate_ts = now

    if store is not None and dns_rows:
        store.add_dns_queries(dns_rows)

    rows = []
    unresolved_bytes = defaultdict(int)
    still_unresolved = []
    if data:
        window_start = float(int(now // window * window) - window)
        resolved = []
        unresolved = []
        for (proto, local_port, dst_ip, dst_port), counters in data.items():
            pid, name = get_process_for_port(local_port, proto, dst_ip, dst_port)
            entry = (proto, local_port, dst_ip, dst_port, counters)
            if pid:
                resolved.append((pid, name, entry))
            else:
                unresolved.append(entry)

        if unresolved:
            try:
                connections = psutil.net_connections(kind="inet")
            except (psutil.AccessDenied, OSError) as exc:
                connections = None
                print(f"[capture] on-demand process attribution unavailable: {exc}")
            if connections is not None:
                _refresh_connection_cache(connections)
                for proto, local_port, dst_ip, dst_port, counters in unresolved:
                    pid, name = get_process_for_port(
                        local_port, proto, dst_ip, dst_port
                    )
                    entry = (proto, local_port, dst_ip, dst_port, counters)
                    if pid:
                        resolved.append((pid, name, entry))
                    else:
                        still_unresolved.append(entry)
                        unresolved_bytes[(proto, local_port, dst_port)] += (
                            counters["bytes_up"] + counters["bytes_down"]
                        )
            else:
                for proto, local_port, dst_ip, dst_port, counters in unresolved:
                    still_unresolved.append(
                        (proto, local_port, dst_ip, dst_port, counters)
                    )
                    unresolved_bytes[(proto, local_port, dst_port)] += (
                        counters["bytes_up"] + counters["bytes_down"]
                    )

        merged = {}
        for pid, name, (proto, local_port, dst_ip, dst_port, counters) in resolved:
            agg = merged.setdefault(
                (pid, name, proto, dst_ip, dst_port), _new_counter()
            )
            for key in agg:
                agg[key] += counters[key]
        # Unresolved flows remain visible and are never assigned a guessed process.
        for proto, local_port, dst_ip, dst_port, counters in still_unresolved:
            key = (0, "unknown", proto, dst_ip, dst_port)
            agg = merged.setdefault(key, _new_counter())
            for counter in agg:
                agg[counter] += counters[counter]

        rows = [
            {
                "window_start": window_start,
                "pid": pid,
                "process": name,
                "proto": proto,
                "dst_ip": dst_ip,
                "dst_port": dst_port,
                "bytes_up": counters["bytes_up"],
                "bytes_down": counters["bytes_down"],
                "packets": counters["packets"],
            }
            for (pid, name, proto, dst_ip, dst_port), counters in merged.items()
        ]

    with _lock:
        _unresolved_history.append(dict(unresolved_bytes))

    if rows:
        _emit(rows)

    if store is not None:
        status = {
            "capture_running": int(running),
            "capture_started": started,
            "last_packet_ts": last_packet_ts,
            "packets_total": packet_total,
            "packets_per_second": packets_per_second,
            "last_flush_ts": now,
            "iface": iface,
            "capture_error": capture_error,
        }
        for key, value in status.items():
            store.set_meta(key, value)


def attribution_debug(n=10):
    """Return unresolved protocol/port combinations ranked by recent byte volume."""
    totals = defaultdict(int)
    with _lock:
        for flush in _unresolved_history:
            for key, byte_count in flush.items():
                totals[key] += byte_count
    return [
        {
            "proto": proto,
            "local_port": local_port,
            "dst_port": dst_port,
            "bytes": byte_count,
        }
        for (proto, local_port, dst_port), byte_count
        in sorted(totals.items(), key=lambda item: item[1], reverse=True)[:max(0, int(n))]
    ]


def _flusher(window):
    while not _stop.wait(window):
        _flush(window)


def _sniffer(iface):
    global _capture_running, _capture_error
    try:
        sniff(prn=_on_packet, store=False, iface=iface, stop_filter=lambda p: _stop.is_set())
    except (PermissionError, OSError) as e:
        with _lock:
            _capture_running = False
            _capture_error = str(e)
        if store is not None:
            store.set_meta("capture_running", 0)
            store.set_meta("capture_error", _capture_error)
        print(f"[capture] cannot sniff: {e}\n"
              "Run as admin/root, make sure Npcap is installed (Windows), "
              "or pass iface=<name>.")
    else:
        with _lock:
            _capture_running = False
        if store is not None:
            store.set_meta("capture_running", 0)


# ---------------------------------------------------------------- public API
def start_capture(iface=None, window=5):
    """Start sniffing in background threads. Returns immediately."""
    global _capture_running, _capture_started, _capture_error, _capture_iface
    global _last_packet_ts, _packets_total, _last_rate_total, _last_rate_ts
    if store is not None:
        store.init_db()
    _stop.clear()
    _refresh_local_ips()
    started = time.time()
    with _lock:
        _capture_running = True
        _capture_started = started
        _capture_error = None
        _capture_iface = iface if iface is not None else "auto"
        _last_packet_ts = None
        _packets_total = 0
        _last_rate_total = 0
        _last_rate_ts = started
        _dns_buffer.clear()
        _unresolved_history.clear()
    if store is not None:
        for key, value in {
            "capture_running": 1,
            "capture_started": started,
            "last_packet_ts": None,
            "packets_total": 0,
            "packets_per_second": 0,
            "last_flush_ts": None,
            "iface": _capture_iface,
            "capture_error": None,
        }.items():
            store.set_meta(key, value)
    for target, args in ((_refresher, ()), (_flusher, (window,)), (_sniffer, (iface,))):
        threading.Thread(target=target, args=args, daemon=True).start()


def stop_capture():
    global _capture_running
    _stop.set()
    with _lock:
        _capture_running = False
    if store is not None:
        store.set_meta("capture_running", 0)


if __name__ == "__main__":
    start_capture()
    print("Capturing... press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        stop_capture()