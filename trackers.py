"""
trackers.py - decides whether a domain is a tracker, and what kind.

Owner: Member 2

Sources, checked in this order for every label of the domain name,
most specific first (a.b.example.com, then b.example.com, then example.com):

1. TELEMETRY_DOMAINS below: a short hand-checked list of telemetry and
   diagnostics endpoints (Windows, Edge, VS Code, Copilot, Firefox ...).
   Neither public list covers these, so they are kept here.
2. Disconnect's services.json (data/disconnect_services.json).
   Its "Content" category means "known company, normal content" (google.com,
   youtube.com, microsoft.com), so a Content match stops the search and the
   domain is NOT a tracker.
3. StevenBlack's unified hosts file (data/stevenblack_hosts.txt).
   It has no categories, so the category is guessed from the name.

The first match wins, so a specific entry such as
v10.events.data.microsoft.com (telemetry) beats microsoft.com (content).

Download or refresh the two lists with:  python trackers.py --update
The backend also downloads them on first start if they are missing.

Contract with the rest of the project (hosts table):
    is_tracker = 1 and category in TRACKER_CATEGORIES
    is_tracker = 0 and category = "Normal"
    LAN addresses get category = "Local" (set in enrich.py)
"""

import json
import os
import re
import sys
import threading
import time
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("NETWATCH_DATA", os.path.join(BASE_DIR, "data"))

DISCONNECT_FILE = os.path.join(DATA_DIR, "disconnect_services.json")
HOSTS_FILE = os.path.join(DATA_DIR, "stevenblack_hosts.txt")

DISCONNECT_URL = ("https://raw.githubusercontent.com/disconnectme/"
                  "disconnect-tracking-protection/master/services.json")
HOSTS_URL = "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts"

TRACKER_CATEGORIES = ("Advertising", "Analytics", "Telemetry", "Social", "Other")
NORMAL = "Normal"

# Hand-checked telemetry and diagnostics endpoints. Suffix match:
# "events.data.microsoft.com" also matches "v10.events.data.microsoft.com".
TELEMETRY_DOMAINS = {
    # Windows and Microsoft apps
    "events.data.microsoft.com": "Telemetry",
    "vortex.data.microsoft.com": "Telemetry",
    "vortex-win.data.microsoft.com": "Telemetry",
    "telemetry.microsoft.com": "Telemetry",
    "pipe.aria.microsoft.com": "Telemetry",
    "nexusrules.officeapps.live.com": "Telemetry",
    "nexus.officeapps.live.com": "Telemetry",
    "arc.msn.com": "Advertising",            # Windows Spotlight / lock-screen ads
    # Microsoft Edge
    "browser.events.data.msn.com": "Telemetry",
    # VS Code and extensions (Application Insights)
    "dc.services.visualstudio.com": "Telemetry",
    "in.applicationinsights.azure.com": "Telemetry",
    "default.exp-tas.com": "Telemetry",      # VS Code experiment service
    # GitHub Copilot
    "telemetry.individual.githubcopilot.com": "Telemetry",
    "telemetry.business.githubcopilot.com": "Telemetry",
    "telemetry.enterprise.githubcopilot.com": "Telemetry",
    "copilot-telemetry.githubusercontent.com": "Telemetry",
    # Firefox, Google, Apple, NVIDIA, others
    "telemetry.mozilla.org": "Telemetry",
    "firebaselogging-pa.googleapis.com": "Telemetry",
    "app-measurement.com": "Analytics",
    "metrics.icloud.com": "Telemetry",
    "events.gfe.nvidia.com": "Telemetry",
    "browser-intake-datadoghq.com": "Telemetry",
    "googletagmanager.com": "Analytics",
}

# Disconnect category -> NetWatch category. None means "not a tracker".
DISCONNECT_MAP = {
    "Advertising": "Advertising",
    "Analytics": "Analytics",
    "Email": "Analytics",
    "EmailAggressive": "Analytics",
    "Social": "Social",
    "FingerprintingInvasive": "Other",
    "FingerprintingGeneral": "Other",
    "Cryptomining": "Other",
    "Content": None,
    "Anti-fraud": None,
    "ConsentManagers": None,
}

# When Disconnect lists a domain in several categories, keep the most telling one.
_PRIORITY = {c: i for i, c in enumerate(("Telemetry", "Advertising", "Analytics", "Social", "Other"))}

# Mail providers that Disconnect lists under Social / Fingerprinting.
NEVER_TRACKER = {"gmail.com", "googlemail.com"}

# Organisation names that are trackers by themselves (used when no domain is known).
TRACKER_ORGS = {"doubleclick": "Advertising", "criteo": "Advertising",
                "taboola": "Advertising", "outbrain": "Advertising"}

_TELEMETRY_WORDS = re.compile(r"telemetry|events\.data|diagnostic|crashlytics|crash-?report|metrics\.")
_ANALYTICS_WORDS = re.compile(r"analytic|stats?\.|statistic|track|pixel|beacon|collect|counter|insight")
_AD_WORDS = re.compile(r"(^|[.\-])ads?\d*([.\-]|$)|adserv|advert|banner|doubleclick|syndication|adnxs|promo")

_lock = threading.Lock()
_disconnect = None      # domain -> category, or None for "content, not a tracker"
_hosts = None           # set of hostnames
_loaded_at = 0.0


# --------------------------------------------------
# Downloading
# --------------------------------------------------

def _download(url, path, timeout=60):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "NetworkWatch/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return len(data)


def update_blocklists(force=False):
    """Downloads both lists into data/. Returns {file: 'ok' | 'kept' | error text}."""
    result = {}
    for url, path in ((DISCONNECT_URL, DISCONNECT_FILE), (HOSTS_URL, HOSTS_FILE)):
        name = os.path.basename(path)
        if os.path.exists(path) and not force:
            result[name] = "kept"
            continue
        try:
            size = _download(url, path)
            result[name] = f"ok ({size // 1024} KB)"
        except Exception as error:
            result[name] = f"failed: {error}"
    reload()
    return result


# --------------------------------------------------
# Loading
# --------------------------------------------------

def _load_disconnect(path):
    index = {}
    with open(path, encoding="utf-8") as f:
        categories = json.load(f).get("categories", {})
    for dc_cat, entries in categories.items():
        cat = DISCONNECT_MAP.get(dc_cat, "Other")
        for entry in entries:
            for company in entry.values():
                for value in company.values():
                    if not isinstance(value, list):     # flags such as "session-replay": "true"
                        continue
                    for domain in value:
                        domain = domain.lower().strip(".")
                        old = index.get(domain, "missing")
                        if old == "missing":
                            index[domain] = cat
                        elif cat is not None and (old is None or _PRIORITY[cat] < _PRIORITY[old]):
                            # A real tracker category beats "Content" for the same domain.
                            index[domain] = cat
    return index


def _load_hosts(path):
    hosts = set()
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.split("#", 1)[0].split()
            if len(parts) >= 2 and parts[0] in ("0.0.0.0", "127.0.0.1"):
                name = parts[1].lower().strip(".")
                if name not in ("localhost", "0.0.0.0", "local", "broadcasthost"):
                    hosts.add(name)
    return hosts


def reload():
    """(Re)loads the list files from data/. Missing files are simply skipped."""
    global _disconnect, _hosts, _loaded_at
    disconnect, hosts = {}, set()
    try:
        disconnect = _load_disconnect(DISCONNECT_FILE)
    except FileNotFoundError:
        pass
    except Exception as error:
        print(f"[trackers] Could not read {DISCONNECT_FILE}: {error}")
    try:
        hosts = _load_hosts(HOSTS_FILE)
    except FileNotFoundError:
        pass
    except Exception as error:
        print(f"[trackers] Could not read {HOSTS_FILE}: {error}")
    with _lock:
        _disconnect, _hosts, _loaded_at = disconnect, hosts, time.time()
    print(f"[trackers] Loaded {len(disconnect)} Disconnect domains, {len(hosts)} hosts entries, "
          f"{len(TELEMETRY_DOMAINS)} telemetry domains.")


def _ensure_loaded():
    if _disconnect is None:
        reload()


def list_info():
    """Counts per source, for status displays."""
    _ensure_loaded()
    return {"disconnect": len(_disconnect), "hosts": len(_hosts),
            "telemetry": len(TELEMETRY_DOMAINS), "loaded_at": _loaded_at}


# --------------------------------------------------
# Classification
# --------------------------------------------------

def _guess_from_name(name):
    if _TELEMETRY_WORDS.search(name):
        return "Telemetry"
    if _ANALYTICS_WORDS.search(name):
        return "Analytics"
    if _AD_WORDS.search(name):
        return "Advertising"
    return "Other"          # StevenBlack also lists malware and scam domains


def classify_domain(domain):
    """
    Returns (is_tracker, category, matched_rule) for one domain name.

    matched_rule says which list and entry decided, for example
    "telemetry:events.data.microsoft.com" or "disconnect:doubleclick.net".
    """
    _ensure_loaded()
    name = str(domain or "").lower().strip().strip(".")
    if not name:
        return 0, NORMAL, None

    labels = name.split(".")
    # Most specific first; never test a bare TLD like "com".
    suffixes = [".".join(labels[i:]) for i in range(len(labels) - 1)]

    # Pass 1: the hand-checked lists always win.
    for suffix in suffixes:
        if suffix in NEVER_TRACKER:
            return 0, NORMAL, f"allow:{suffix}"
        if suffix in TELEMETRY_DOMAINS:
            return 1, TELEMETRY_DOMAINS[suffix], f"telemetry:{suffix}"

    # Pass 2: public lists, most specific entry wins.
    for suffix in suffixes:
        if suffix in _disconnect:
            cat = _disconnect[suffix]
            if cat is None:
                return 0, NORMAL, f"disconnect-content:{suffix}"
            return 1, cat, f"disconnect:{suffix}"
        if suffix in _hosts:
            return 1, _hosts_category(name, suffixes), f"hosts:{suffix}"
    return 0, NORMAL, None


def _hosts_category(name, suffixes):
    """StevenBlack has no categories: borrow Disconnect's for a parent domain, else guess."""
    for suffix in suffixes:
        cat = _disconnect.get(suffix)
        if cat:
            return cat
    return _guess_from_name(name)


def classify(domain=None, org=None, isp=None):
    """Domain first; organisation name as a fallback. Returns (is_tracker, category, rule)."""
    is_tracker, category, rule = classify_domain(domain)
    if is_tracker or rule:
        return is_tracker, category, rule
    text = f"{org or ''} {isp or ''}".lower()
    for word, cat in TRACKER_ORGS.items():
        if word in text:
            return 1, cat, f"org:{word}"
    return 0, NORMAL, None


if __name__ == "__main__":
    if "--update" in sys.argv:
        for name, state in update_blocklists(force=True).items():
            print(f"{name}: {state}")
    for arg in sys.argv[1:]:
        if not arg.startswith("--"):
            print(arg, "->", classify_domain(arg))
