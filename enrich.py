"""
enrich.py - Network Watch destination enrichment.

Owner: Member 2

For every destination IP seen in the flows table it fills the hosts table with:
- location and network owner from the free ipwho.is API (country, city,
  coordinates, ASN, organisation, ISP)
- a domain name (the DNS answer captured by capture.py, else reverse DNS)
- tracker status and category from trackers.py (local blocklists, no network)

How it saves the free API allowance (about 1,000 lookups per day):
- the hosts table is the cache: an IP that already has a country is never
  looked up again; when only its domain changes it is re-classified locally
- a persistent daily counter (data/enrich_state.json) stops at 900 lookups,
  even across restarts
- HTTP 429 pauses all lookups, starting at 10 minutes and doubling up to 6 hours
- failed IPs are retried after an hour, and requests are spaced 1.5 s apart

Environment variables:
    ENRICH_ONLINE=0          no network calls at all: no ipwho.is, no reverse DNS,
                             no blocklist download. Tracker classification still works
                             on captured DNS names. Locations stay empty.
    NETWATCH_HOME_COUNTRY=PK two-letter code of the user's country. If not set, it is
                             looked up once from this laptop's public IP.
    NETWATCH_DATA=...        folder for blocklists and state (default: data/ next to this file)

Functions the dashboard can call (they read files and the database only):
    enrich_backlog()   number of destinations still waiting for enrichment
    status()           dict with backlog, lookups today, pause state, list sizes
    home_country()     two-letter code of the user's country, or None
    home_location()    approximate city and coordinates of this laptop, or None
    is_domestic(code)  True / False / None (unknown)
"""

import ipaddress
import json
import os
import socket
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

import store
import trackers

API_URL = "https://ipwho.is/{}"

ONLINE = os.environ.get("ENRICH_ONLINE", "1").strip().lower() not in ("0", "false", "no", "off")

LOOKUP_INTERVAL = 5          # seconds between passes over the backlog
REQUEST_GAP = 1.5            # seconds between two API requests
REQUEST_TIMEOUT = 10
REVERSE_DNS_TIMEOUT = 2
MAX_LOOKUPS_PER_DAY = 900    # safety margin below the free limit of 1,000/day
MAX_LOOKUPS_PER_PASS = 20
RETRY_AFTER = 3600           # seconds before a failed IP is tried again
PAUSE_START, PAUSE_MAX = 600, 6 * 3600

DATA_DIR = trackers.DATA_DIR
STATE_FILE = os.path.join(DATA_DIR, "enrich_state.json")
STATUS_FILE = os.path.join(DATA_DIR, "enrich_status.json")

_last_attempt = {}           # ip -> time of the last failed API attempt
_classified = {}             # ip -> domain last classified (avoids rewriting the same row)
_pause_until = 0.0
_pause_length = PAUSE_START
_last_request = 0.0
_dns_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="rdns")


# --------------------------------------------------
# Small helpers
# --------------------------------------------------

def is_global_ip(ip):
    """
    True only for public unicast addresses worth locating.
    Multicast (224.0.0.251 mDNS, ff02::fb, ff02::1:2 DHCPv6) and reserved ranges stay
    on the local network, and Python's is_global alone lets some of them through.
    """
    try:
        address = ipaddress.ip_address(str(ip))
    except ValueError:
        return False
    return (address.is_global and not address.is_multicast
            and not address.is_reserved and not address.is_link_local)


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def _load_state():
    state = _read_json(STATE_FILE, {})
    today = time.strftime("%Y-%m-%d")
    if state.get("day") != today:
        state.update(day=today, lookups=0)
    return state


def _count_lookup(state):
    state["lookups"] = state.get("lookups", 0) + 1
    _write_json(STATE_FILE, state)


# --------------------------------------------------
# Network lookups
# --------------------------------------------------

def reverse_lookup(ip):
    """Best-effort reverse DNS with a hard timeout (gethostbyaddr can hang for 10+ s)."""
    if not ONLINE:
        return None

    def _lookup():
        try:
            return socket.gethostbyaddr(ip)[0]
        except (socket.herror, socket.gaierror, OSError):
            return None

    try:
        return _dns_pool.submit(_lookup).result(timeout=REVERSE_DNS_TIMEOUT)
    except FutureTimeout:
        return None


def api_lookup(ip=""):
    """
    Queries ipwho.is for one IP (empty string = this laptop's own public IP).
    Returns the JSON dict, or None on failure. Handles pacing and HTTP 429.
    """
    global _pause_until, _pause_length, _last_request

    wait = REQUEST_GAP - (time.time() - _last_request)
    if wait > 0:
        time.sleep(wait)
    _last_request = time.time()

    request = urllib.request.Request(API_URL.format(ip), headers={"User-Agent": "NetworkWatch/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 429:
            _pause_until = time.time() + _pause_length
            print(f"[enrich] Rate limited by ipwho.is, pausing lookups for {_pause_length // 60} minutes.")
            _pause_length = min(_pause_length * 2, PAUSE_MAX)
        else:
            print(f"[enrich] HTTP error for {ip or 'self'}: {error.code}")
        return None
    except Exception as error:
        print(f"[enrich] Lookup failed for {ip or 'self'}: {error}")
        return None

    if not result.get("success"):
        message = str(result.get("message", "Unknown error"))
        print(f"[enrich] API lookup unsuccessful for {ip or 'self'}: {message}")
        if "limit" in message.lower():          # quota message without a 429 status
            _pause_until = time.time() + _pause_length
            _pause_length = min(_pause_length * 2, PAUSE_MAX)
        return None

    _pause_length = PAUSE_START                 # a success resets the backoff
    return result


def _can_query(state):
    return ONLINE and time.time() >= _pause_until and state.get("lookups", 0) < MAX_LOOKUPS_PER_DAY


# --------------------------------------------------
# Building host rows
# --------------------------------------------------

def _classification(ip, domain, org=None, isp=None):
    is_tracker, category, _rule = trackers.classify(domain=domain, org=org, isp=isp)
    return {"ip": ip, "is_tracker": is_tracker, "category": category}


def _local_row(ip, domain):
    return {"ip": ip, "domain": domain, "country": "LAN", "country_code": None, "continent": None,
            "region": None, "city": "Local Network", "lat": None, "lon": None, "asn": None,
            "org": "Local Network", "isp": None, "connection_domain": None,
            "is_tracker": 0, "category": "Local"}


def _geo_row(ip, result, domain):
    connection = result.get("connection") or {}
    org, isp = connection.get("org"), connection.get("isp")
    row = {
        "ip": ip,
        "domain": domain,
        "country": result.get("country"),
        "country_code": result.get("country_code"),
        "continent": result.get("continent"),
        "region": result.get("region"),
        "city": result.get("city"),
        "lat": result.get("latitude"),
        "lon": result.get("longitude"),
        "asn": connection.get("asn"),
        "org": org,
        "isp": isp,
        "connection_domain": connection.get("domain"),   # the network owner's domain, kept separate
    }
    row.update(_classification(ip, domain, org, isp))
    return row


def enrich_ip(ip, known_domain=None):
    """
    Full enrichment of one IP (kept for compatibility with older callers).
    Returns a host row, or None if the API lookup failed.
    """
    if not is_global_ip(ip):
        return _local_row(ip, known_domain)
    result = api_lookup(ip)
    if result is None:
        return None
    return _geo_row(ip, result, known_domain or reverse_lookup(ip))


# --------------------------------------------------
# Home country (for domestic versus international traffic)
# --------------------------------------------------

def _detect_home_country(state):
    override = os.environ.get("NETWATCH_HOME_COUNTRY", "").strip().upper()
    if override:
        state["home"] = {"country_code": override, "country": None, "source": "NETWATCH_HOME_COUNTRY"}
        _write_json(STATE_FILE, state)
        return
    home = state.get("home") or {}
    if (home.get("country_code") and home.get("lat") is not None) or not _can_query(state):
        return
    result = api_lookup("")
    _count_lookup(state)
    if result:
        state["home"] = {"country_code": result.get("country_code"), "country": result.get("country"),
                         "city": result.get("city"), "lat": result.get("latitude"),
                         "lon": result.get("longitude"), "source": "public IP lookup", "checked": time.time()}
        _write_json(STATE_FILE, state)
        print(f"[enrich] Home country: {result.get('country')}")


def home_country():
    """Two-letter code of the user's country, or None if not known yet."""
    override = os.environ.get("NETWATCH_HOME_COUNTRY", "").strip().upper()
    if override:
        return override
    return (_read_json(STATE_FILE, {}).get("home") or {}).get("country_code")


def home_location():
    """{'city', 'country', 'lat', 'lon'} of this laptop from its public IP, or None if not known yet."""
    home = _read_json(STATE_FILE, {}).get("home") or {}
    if home.get("lat") is None or home.get("lon") is None:
        return None
    return {k: home.get(k) for k in ("city", "country", "country_code", "lat", "lon")}


def is_domestic(country_code):
    """True if the destination is in the user's country, None if either side is unknown."""
    home = home_country()
    if not home or not country_code or country_code in ("??", "LAN"):
        return None
    return str(country_code).upper() == home


# --------------------------------------------------
# Status for the dashboard
# --------------------------------------------------

def enrich_backlog():
    """Number of destination IPs that still wait for enrichment (reads the database)."""
    try:
        return len(store.get_pending_ips())
    except Exception:
        return None


def status():
    """Last status written by the enrichment loop, plus a fresh backlog count."""
    data = _read_json(STATUS_FILE, {})
    data["backlog"] = enrich_backlog()
    data.setdefault("online", ONLINE)
    data.setdefault("daily_limit", MAX_LOOKUPS_PER_DAY)
    data["home_country"] = home_country()
    return data


def _write_status(state, backlog):
    _write_json(STATUS_FILE, {
        "online": ONLINE,
        "backlog": backlog,
        "lookups_today": state.get("lookups", 0),
        "daily_limit": MAX_LOOKUPS_PER_DAY,
        "paused_until": _pause_until if _pause_until > time.time() else None,
        "lists": trackers.list_info(),
        "updated": time.time(),
    })


# --------------------------------------------------
# Main loop
# --------------------------------------------------

def _hosts_frame():
    """hosts table with empty cells as None (pandas gives NaN, and NaN counts as True)."""
    df = store.get_hosts()
    return df.astype(object).where(df.notna(), None)


def reclassify_all():
    """Re-checks every stored host against the current blocklists (local, fast)."""
    hosts = _hosts_frame()
    changed = 0
    for row in hosts.itertuples(index=False):
        if row.category == "Local":
            continue
        new = _classification(row.ip, row.domain, row.org, row.isp)
        if row.is_tracker != new["is_tracker"] or row.category != new["category"]:
            store.upsert_host(new)
            changed += 1
        _classified[row.ip] = row.domain
    print(f"[enrich] Re-classified {len(hosts)} stored hosts, {changed} changed.")


def _process(ip, host, state):
    """Handles one pending IP. Returns True if it used an API lookup."""
    domain = host.get("domain")
    country = host.get("country")

    if not is_global_ip(ip):
        if _classified.get(ip, "missing") != domain or country != "LAN":
            store.upsert_host(_local_row(ip, domain))
            _classified[ip] = domain
        return False

    # Already located: only the domain changed, so re-classify locally.
    if country and country != "??":
        store.upsert_host(_classification(ip, domain, host.get("org"), host.get("isp")))
        _classified[ip] = domain
        return False

    # Needs a location.
    recently_failed = time.time() - _last_attempt.get(ip, 0) < RETRY_AFTER
    if not recently_failed and _can_query(state):
        result = api_lookup(ip)
        _count_lookup(state)
        if result is not None:
            row = _geo_row(ip, result, domain or reverse_lookup(ip))
            store.upsert_host(row)
            _classified[ip] = row["domain"]
            _last_attempt.pop(ip, None)
            print(f"[enrich] {ip} -> {row.get('city')}, {row.get('country')}"
                  f"{'  [' + row['category'] + ']' if row['is_tracker'] else ''}")
            return True
        _last_attempt[ip] = time.time()

    # No location for now: still store the tracker classification, once per domain.
    if _classified.get(ip, "missing") != domain:
        store.upsert_host(_classification(ip, domain, host.get("org"), host.get("isp")))
        _classified[ip] = domain
    return False


def run_enrichment_loop():
    """Main loop, started by run_backend.py."""
    print(f"[enrich] Enrichment loop started ({'online: ipwho.is' if ONLINE else 'offline: ENRICH_ONLINE=0'}).")

    if ONLINE and not (os.path.exists(trackers.DISCONNECT_FILE) and os.path.exists(trackers.HOSTS_FILE)):
        print("[enrich] Blocklists missing, downloading them into data/ ...")
        for name, state_text in trackers.update_blocklists().items():
            print(f"[enrich]   {name}: {state_text}")
    trackers.reload()

    try:
        reclassify_all()
    except Exception as error:
        print(f"[enrich] Re-classification failed: {error}")

    state = _load_state()
    try:
        _detect_home_country(state)
    except Exception as error:
        print(f"[enrich] Home country lookup failed: {error}")

    limit_warned = False
    while True:
        try:
            state = _load_state()                    # also resets the counter at midnight
            pending = store.get_pending_ips()
            hosts = _hosts_frame().set_index("ip").to_dict("index") if pending else {}

            used = 0
            for ip in pending:
                if used >= MAX_LOOKUPS_PER_PASS:
                    break
                try:
                    if _process(ip, hosts.get(ip, {}), state):
                        used += 1
                except Exception as error:
                    print(f"[enrich] Error processing {ip}: {error}")

            if ONLINE and state.get("lookups", 0) >= MAX_LOOKUPS_PER_DAY and not limit_warned:
                print("[enrich] Daily lookup limit reached; new locations resume tomorrow.")
                limit_warned = True
            elif state.get("lookups", 0) < MAX_LOOKUPS_PER_DAY:
                limit_warned = False

            _write_status(state, len(pending))
        except Exception as error:
            print(f"[enrich] Loop error: {error}")

        time.sleep(LOOKUP_INTERVAL)


if __name__ == "__main__":
    run_enrichment_loop()
