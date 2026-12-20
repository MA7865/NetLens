"""Analyze captured flows and generate evidence-backed alerts."""
import ctypes
import ipaddress
import json
import math
import os
import time
from collections import defaultdict, deque

import stats
import store


def _env_int(name, default, minimum=0):
    """Read an integer setting and reject invalid threshold configuration."""
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as error:
        raise ValueError(f"{name} must be an integer") from error
    if parsed < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    return parsed


def _env_float(name, default, minimum=0.0):
    """Read a finite numeric setting and reject invalid threshold configuration."""
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        parsed = float(value)
    except ValueError as error:
        raise ValueError(f"{name} must be a number") from error
    if not math.isfinite(parsed) or parsed < minimum:
        raise ValueError(f"{name} must be finite and at least {minimum}")
    return parsed


CHECK_INTERVAL = 5
FLOW_WINDOW_SECONDS = 5
ACTIVE_FLOW_SECONDS = _env_int("NETWATCH_ANALYZE_ACTIVE_SECONDS", 60, minimum=1)
BASELINE_WINDOW_SECONDS = _env_int("NETWATCH_SPIKE_BASELINE_SECONDS", 1800, minimum=1)
SPIKE_MIN_HISTORY_SECONDS = _env_int("NETWATCH_SPIKE_MIN_HISTORY_SECONDS", 300, minimum=1)
SPIKE_FACTOR = _env_float("NETWATCH_SPIKE_FACTOR", 5.0, minimum=0.01)
SPIKE_MIN_BYTES = _env_int("NETWATCH_SPIKE_MIN_BYTES", 256 * 1024, minimum=1)
LARGE_UPLOAD_THRESHOLD = _env_int(
    "NETWATCH_LARGE_UPLOAD_BYTES", 5 * 1024 * 1024, minimum=1
)
TRACKER_UPLOAD_THRESHOLD = _env_int(
    "NETWATCH_TRACKER_UPLOAD_BYTES", 512 * 1024, minimum=1
)
IDLE_SECONDS_THRESHOLD = _env_int("NETWATCH_IDLE_SECONDS", 120, minimum=1)
IDLE_WINDOW_SECONDS = _env_int("NETWATCH_IDLE_WINDOW_SECONDS", 60, minimum=1)
IDLE_BYTES_THRESHOLD = _env_int(
    "NETWATCH_IDLE_BYTES", 5 * 1024 * 1024, minimum=1
)
NEW_DESTINATION_AGE_SECONDS = _env_int(
    "NETWATCH_NEW_DESTINATION_AGE_SECONDS", 600, minimum=1
)
NEW_DESTINATION_BYTES = _env_int(
    "NETWATCH_NEW_DESTINATION_BYTES", 100 * 1024, minimum=1
)
NEW_DESTINATION_WARMUP_SECONDS = _env_int(
    "NETWATCH_NEW_DESTINATION_WARMUP_SECONDS", 600
)
LONG_CAPTURE_GAP_SECONDS = _env_int(
    "NETWATCH_LONG_CAPTURE_GAP_SECONDS", 60, minimum=1
)
SPIKE_COOLDOWN_SECONDS = _env_int("NETWATCH_SPIKE_COOLDOWN_SECONDS", 600)
LARGE_UPLOAD_COOLDOWN_SECONDS = _env_int(
    "NETWATCH_LARGE_UPLOAD_COOLDOWN_SECONDS", 600
)
IDLE_TRANSFER_COOLDOWN_SECONDS = _env_int(
    "NETWATCH_IDLE_TRANSFER_COOLDOWN_SECONDS", 900
)
TRACKER_UPLOAD_COOLDOWN_SECONDS = _env_int(
    "NETWATCH_TRACKER_UPLOAD_COOLDOWN_SECONDS", 1800
)
FIRST_TRACKER_COOLDOWN_SECONDS = _env_int(
    "NETWATCH_FIRST_TRACKER_COOLDOWN_SECONDS", 24 * 60 * 60
)
NEW_DESTINATION_COOLDOWN_SECONDS = _env_int(
    "NETWATCH_NEW_DESTINATION_COOLDOWN_SECONDS", 24 * 60 * 60
)
MAX_PROCESSED_FLOWS = _env_int("NETWATCH_MAX_PROCESSED_FLOWS", 10000, minimum=1)

_WARMUP_UNTIL_META = "analysis_new_destination_warmup_until"
_LAST_FLUSH_SEEN_META = "analysis_last_flush_seen"
_STALE_FLUSH_MARKER_META = "analysis_stale_flush_marker"
_UNKNOWN_TEXT = {"", "nan", "none", "null", "n/a", "na", "unknown", "<na>"}

_processed = set()
_processed_order = deque()


def safe_number(value, default=0):
    """Convert a value to a finite float, returning default for invalid values."""
    try:
        number = float(value)
        if math.isnan(number) or math.isinf(number):
            return default
        return number
    except (TypeError, ValueError):
        return default


def _clean_text(value):
    """Normalize an optional database text value without inventing a label."""
    if value is None:
        return None
    try:
        if math.isnan(float(value)):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    if text.lower() in {"", "nan", "none", "null"}:
        return None
    return text


def _destination_text(value):
    text = _clean_text(value)
    if text is None or text.lower() in _UNKNOWN_TEXT:
        return None
    return text


def _display_process(process):
    return "unknown application" if process.lower() in _UNKNOWN_TEXT else process


def _format_bytes(value):
    amount = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(amount) < 1024 or unit == "TB":
            return f"{amount:.0f} {unit}" if unit == "B" else f"{amount:.1f} {unit}"
        amount /= 1024


def _format_idle_duration(seconds):
    if seconds < 60:
        return f"{int(seconds)} sec"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min"
    hours = int(minutes // 60)
    return f"{hours} hr"


def idle_seconds():
    """Return Windows last-input idle duration, or None when unavailable."""
    if os.name != "nt":
        return None

    class _LastInputInfo(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    info = _LastInputInfo()
    info.cbSize = ctypes.sizeof(info)
    try:
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        tick_count = ctypes.windll.kernel32.GetTickCount()
    except (AttributeError, OSError, ctypes.ArgumentError, ValueError):
        return None
    elapsed_ms = (tick_count - info.dwTime) & 0xFFFFFFFF
    return elapsed_ms / 1000


def already_processed(key):
    """Record a bounded processing key and return whether it was seen before."""
    if key in _processed:
        return True

    _processed.add(key)
    _processed_order.append(key)

    if len(_processed_order) > MAX_PROCESSED_FLOWS:
        oldest = _processed_order.popleft()
        _processed.discard(oldest)

    return False


def _flow_key(flow):
    """Build a stable flow identity that does not change with tracker enrichment."""
    timestamp = flow["timestamp"]
    port = flow["dst_port"]
    pid = flow["pid"]
    return (
        round(timestamp, 3) if timestamp is not None else None,
        str(pid) if pid is not None else "",
        flow["process_key"],
        (flow["destination"] or "").casefold(),
        (flow["proto"] or "").casefold(),
        int(port) if port is not None else None,
    )


def _normalize_flow(row):
    process = _clean_text(row.get("process")) or "unknown"
    process_key = process.casefold()
    tracker_value = safe_number(row.get("is_tracker"), default=None)
    is_tracker = int(tracker_value) if tracker_value in (0, 1) else None
    return {
        "timestamp": safe_number(row.get("window_start"), default=None),
        "pid": safe_number(row.get("pid"), default=None),
        "process": process,
        "process_key": process_key,
        "destination": _destination_text(row.get("dst_ip")),
        "domain": _destination_text(row.get("domain")),
        "proto": _clean_text(row.get("proto")),
        "dst_port": safe_number(row.get("dst_port"), default=None),
        "bytes_up": safe_number(row.get("bytes_up"), default=None),
        "bytes_down": safe_number(row.get("bytes_down"), default=None),
        "is_tracker": is_tracker,
        "category": _clean_text(row.get("category")),
        "first_seen": safe_number(row.get("first_seen"), default=None),
    }


def _baseline_average(window_totals, process_key, timestamp):
    """Return the per-five-second upload baseline and its observed history span."""
    process_windows = window_totals.get(process_key, {})
    previous = [
        (window_start, byte_count)
        for window_start, byte_count in process_windows.items()
        if timestamp - BASELINE_WINDOW_SECONDS <= window_start < timestamp
    ]
    if not previous:
        return None, None

    oldest = min(window_start for window_start, _ in previous)
    history_seconds = timestamp - oldest
    if history_seconds < SPIKE_MIN_HISTORY_SECONDS:
        return None, history_seconds

    elapsed_windows = max(
        1,
        math.ceil(min(history_seconds, BASELINE_WINDOW_SECONDS) / FLOW_WINDOW_SECONDS),
    )
    max_windows = max(1, math.ceil(BASELINE_WINDOW_SECONDS / FLOW_WINDOW_SECONDS))
    elapsed_windows = min(elapsed_windows, max_windows)
    average = sum(byte_count for _, byte_count in previous) / elapsed_windows
    return average, history_seconds


def _new_destination_warmup_active(now):
    """Persist a first-run and long-capture-gap warm-up for new-destination alerts."""
    warmup_until = safe_number(
        store.get_meta(_WARMUP_UNTIL_META), default=None
    )
    changed = False
    if warmup_until is None:
        database_created_at = safe_number(
            store.get_meta("database_created_at"), default=None
        )
        warmup_start = database_created_at if database_created_at is not None else now
        warmup_until = warmup_start + NEW_DESTINATION_WARMUP_SECONDS
        changed = True

    last_flush = safe_number(store.get_meta("last_flush_ts"), default=None)
    seen_flush = safe_number(store.get_meta(_LAST_FLUSH_SEEN_META), default=None)
    stale_marker = safe_number(
        store.get_meta(_STALE_FLUSH_MARKER_META), default=None
    )

    if last_flush is not None:
        if seen_flush is None or last_flush != seen_flush:
            gap = now - last_flush if seen_flush is None else last_flush - seen_flush
            if gap > LONG_CAPTURE_GAP_SECONDS:
                warmup_until = max(
                    warmup_until, now + NEW_DESTINATION_WARMUP_SECONDS
                )
                changed = True
            store.set_meta(_LAST_FLUSH_SEEN_META, last_flush)
            if stale_marker is not None and stale_marker != last_flush:
                store.set_meta(_STALE_FLUSH_MARKER_META, None)

        if (
            now - last_flush > LONG_CAPTURE_GAP_SECONDS
            and stale_marker != last_flush
        ):
            warmup_until = max(
                warmup_until, now + NEW_DESTINATION_WARMUP_SECONDS
            )
            store.set_meta(_STALE_FLUSH_MARKER_META, last_flush)
            changed = True

    if changed:
        store.set_meta(_WARMUP_UNTIL_META, warmup_until)
    return now < warmup_until


def _is_public_destination(value):
    if not value:
        return False
    try:
        return ipaddress.ip_address(value).is_global
    except ValueError:
        return False


def _send_alert(
    flow,
    severity,
    kind,
    message,
    byte_count,
    evidence,
    dedupe_key,
    cooldown,
    system_idle,
    upload_ratio=None,
):
    evidence_details = dict(evidence)
    evidence_details["risk_factors"] = {
        "is_tracker": flow["is_tracker"],
        "upload_ratio": upload_ratio,
        "idle": bool(system_idle),
    }
    evidence_json = json.dumps(
        evidence_details, ensure_ascii=False, allow_nan=False
    )
    risk = stats.risk_score(
        severity,
        is_tracker=flow["is_tracker"] == 1,
        upload_ratio=upload_ratio,
        idle=system_idle,
    )
    return store.add_alert(
        flow["process"],
        severity,
        kind,
        message,
        risk=risk,
        destination=flow["destination"],
        domain=flow["domain"],
        bytes=int(byte_count),
        evidence=evidence_json,
        dedupe_key=dedupe_key,
        cooldown=cooldown,
    )


def analyze_flows():
    """Evaluate recent 5-second flow rows against alert rules and cooldowns."""
    now = time.time()
    lookback = max(
        BASELINE_WINDOW_SECONDS,
        IDLE_WINDOW_SECONDS,
        NEW_DESTINATION_AGE_SECONDS,
    ) + ACTIVE_FLOW_SECONDS
    flows = store.get_flows(since_seconds=lookback)
    if flows is None:
        _new_destination_warmup_active(now)
        return

    warmup_active = _new_destination_warmup_active(now)
    if flows.empty:
        return

    records = [
        _normalize_flow(row)
        for row in flows.to_dict("records")
    ]
    records = [row for row in records if row["timestamp"] is not None]
    if not records:
        return

    window_totals = defaultdict(dict)
    idle_uploads = defaultdict(float)
    idle_downloads = defaultdict(float)
    idle_destination_bytes = defaultdict(float)
    destination_downloads = defaultdict(list)

    for row in records:
        timestamp = row["timestamp"]
        process_key = row["process_key"]
        if row["bytes_up"] is not None:
            windows = window_totals[process_key]
            windows[timestamp] = windows.get(timestamp, 0.0) + row["bytes_up"]

        if now - IDLE_WINDOW_SECONDS <= timestamp <= now + FLOW_WINDOW_SECONDS:
            if row["bytes_up"] is not None:
                idle_uploads[process_key] += row["bytes_up"]
                if row["destination"] is not None:
                    idle_destination_bytes[
                        (process_key, row["destination"].casefold(), "upload")
                    ] += row["bytes_up"]
            if row["bytes_down"] is not None:
                idle_downloads[process_key] += row["bytes_down"]
                if row["destination"] is not None:
                    idle_destination_bytes[
                        (process_key, row["destination"].casefold(), "download")
                    ] += row["bytes_down"]

        if row["destination"] is not None and row["bytes_down"] is not None:
            destination_downloads[
                (process_key, row["destination"].casefold())
            ].append((timestamp, row["bytes_down"]))

    current_flows = [
        row for row in records
        if now - ACTIVE_FLOW_SECONDS <= row["timestamp"] <= now + FLOW_WINDOW_SECONDS
    ]
    if not current_flows:
        return

    idle_duration = idle_seconds()
    system_idle = (
        idle_duration is not None
        and idle_duration >= IDLE_SECONDS_THRESHOLD
    )

    for flow in current_flows:
        flow_key = _flow_key(flow)
        process = flow["process"]
        process_label = _display_process(process)
        destination = flow["destination"]
        domain = flow["domain"]
        target_label = (
            f"{destination} ({domain})"
            if destination and domain
            else destination or domain or "an unknown destination"
        )
        bytes_up = flow["bytes_up"]
        tracker = flow["is_tracker"]

        baseline, history_seconds = _baseline_average(
            window_totals, flow["process_key"], flow["timestamp"]
        )
        upload_ratio = (
            bytes_up / baseline
            if bytes_up is not None and baseline is not None and baseline > 0
            else None
        )

        if not already_processed(("spike", flow_key)):
            if (
                bytes_up is not None
                and baseline is not None
                and bytes_up >= SPIKE_FACTOR * baseline
                and bytes_up >= SPIKE_MIN_BYTES
            ):
                _send_alert(
                    flow,
                    "warn",
                    "Upload Spike",
                    f"{process_label} uploaded {_format_bytes(bytes_up)} to "
                    f"{target_label} ({SPIKE_FACTOR:g}x its recent baseline).",
                    bytes_up,
                    {
                        "bytes_up": int(bytes_up),
                        "baseline_bytes_up_per_5s": round(baseline, 2),
                        "upload_ratio": upload_ratio,
                        "spike_factor": SPIKE_FACTOR,
                        "minimum_bytes_up": SPIKE_MIN_BYTES,
                        "history_seconds": round(history_seconds, 2),
                    },
                    f"spike:{process}",
                    SPIKE_COOLDOWN_SECONDS,
                    system_idle,
                    upload_ratio=upload_ratio,
                )

        if not already_processed(("large", flow_key)):
            if bytes_up is not None and bytes_up >= LARGE_UPLOAD_THRESHOLD:
                _send_alert(
                    flow,
                    "high",
                    "Large Upload",
                    f"{process_label} uploaded {_format_bytes(bytes_up)} to "
                    f"{target_label}.",
                    bytes_up,
                    {
                        "bytes_up": int(bytes_up),
                        "threshold_bytes_up": LARGE_UPLOAD_THRESHOLD,
                    },
                    f"large:{process}:{destination or 'unknown'}",
                    LARGE_UPLOAD_COOLDOWN_SECONDS,
                    system_idle,
                    upload_ratio=upload_ratio,
                )

        if not already_processed(("idle", flow_key)):
            app_upload = idle_uploads.get(flow["process_key"], 0.0)
            app_download = idle_downloads.get(flow["process_key"], 0.0)
            idle_amount = max(app_upload, app_download)
            if (
                system_idle
                and idle_amount >= IDLE_BYTES_THRESHOLD
            ):
                downloading = app_download >= app_upload
                direction = "downloaded" if downloading else "uploaded"
                preposition = "from" if downloading else "to"
                direction_key = "download" if downloading else "upload"
                destination_totals = [
                    (ip, amount)
                    for (key, ip, traffic_direction), amount
                    in idle_destination_bytes.items()
                    if key == flow["process_key"]
                    and traffic_direction == direction_key
                    and amount > 0
                ]
                destination_totals.sort(key=lambda item: item[1], reverse=True)
                destination_count = len(destination_totals)
                alert_flow = flow
                dominant_destination_bytes = None
                if destination_totals:
                    dominant_ip = destination_totals[0][0]
                    dominant_destination_bytes = destination_totals[0][1]
                    alert_flow = next(
                        (
                            row for row in records
                            if row["process_key"] == flow["process_key"]
                            and row["destination"]
                            and row["destination"].casefold() == dominant_ip
                        ),
                        flow,
                    )
                alert_target = (
                    f"{alert_flow['destination']} ({alert_flow['domain']})"
                    if alert_flow["destination"] and alert_flow["domain"]
                    else alert_flow["destination"] or alert_flow["domain"]
                    or "an unknown destination"
                )
                if idle_duration is not None:
                    idle_phrase = _format_idle_duration(idle_duration)
                else:
                    idle_phrase = "at least the configured idle interval"
                if destination_count > 1:
                    message = (
                        f"{process_label} {direction} {_format_bytes(idle_amount)} "
                        f"in the last {IDLE_WINDOW_SECONDS} seconds across "
                        f"{destination_count} destinations, including "
                        f"{alert_target}, while you were idle for {idle_phrase}."
                    )
                else:
                    message = (
                        f"{process_label} {direction} {_format_bytes(idle_amount)} "
                        f"{preposition} {alert_target} while you were idle for "
                        f"{idle_phrase}."
                    )
                _send_alert(
                    alert_flow,
                    "high",
                    "Idle Transfer",
                    message,
                    idle_amount,
                    {
                        "bytes_up_last_60s": int(app_upload),
                        "bytes_down_last_60s": int(app_download),
                        "threshold_bytes": IDLE_BYTES_THRESHOLD,
                        "idle_seconds": round(idle_duration, 2),
                        "window_seconds": IDLE_WINDOW_SECONDS,
                        "destinations_in_window": destination_count,
                        "dominant_destination_bytes": (
                            int(dominant_destination_bytes)
                            if dominant_destination_bytes is not None
                            else None
                        ),
                    },
                    f"idle:{process}",
                    IDLE_TRANSFER_COOLDOWN_SECONDS,
                    True,
                    upload_ratio=upload_ratio,
                )

        if tracker == 1:
            if not already_processed(("tracker_upload", flow_key)):
                if bytes_up is not None and bytes_up >= TRACKER_UPLOAD_THRESHOLD:
                    _send_alert(
                        flow,
                        "warn",
                        "Tracker Upload",
                        f"{process_label} uploaded {_format_bytes(bytes_up)} to "
                        f"known tracker {target_label}.",
                        bytes_up,
                        {
                            "bytes_up": int(bytes_up),
                            "threshold_bytes_up": TRACKER_UPLOAD_THRESHOLD,
                        },
                        f"tracker:{process}:{destination or domain or 'unknown'}",
                        TRACKER_UPLOAD_COOLDOWN_SECONDS,
                        system_idle,
                        upload_ratio=upload_ratio,
                    )

            if not already_processed(("first_tracker", flow_key)):
                if destination and bytes_up is not None and bytes_up > 0:
                    category = (flow["category"] or "").strip().lower()
                    severity = (
                        "warn" if category in ("advertising", "telemetry")
                        else "info"
                    )
                    tracker_target = domain or destination
                    _send_alert(
                        flow,
                        severity,
                        "First Tracker Contact",
                        f"{process_label} first sent data to known tracker "
                        f"{tracker_target}.",
                        bytes_up,
                        {
                            "bytes_up": int(bytes_up),
                            "is_tracker": 1,
                            "category": flow["category"],
                        },
                        f"firsttracker:{process}:{tracker_target}",
                        FIRST_TRACKER_COOLDOWN_SECONDS,
                        system_idle,
                        upload_ratio=upload_ratio,
                    )

        if not warmup_active and destination:
            if not already_processed(("new_destination", flow_key)):
                first_seen = flow["first_seen"]
                if first_seen is None:
                    first_seen = safe_number(
                        store.get_first_seen(destination), default=None
                    )
                new_enough = (
                    first_seen is not None
                    and now - NEW_DESTINATION_AGE_SECONDS <= first_seen <= now
                )
                downloads = sum(
                    amount
                    for timestamp, amount in destination_downloads.get(
                        (flow["process_key"], destination.casefold()), []
                    )
                    if first_seen is not None and timestamp >= first_seen
                )
                if (
                    _is_public_destination(destination)
                    and new_enough
                    and downloads >= NEW_DESTINATION_BYTES
                ):
                    _send_alert(
                        flow,
                        "info",
                        "New Destination",
                        f"{process_label} received {_format_bytes(downloads)} "
                        f"from new public destination {target_label}.",
                        downloads,
                        {
                            "bytes_down_since_first_seen": int(downloads),
                            "threshold_bytes_down": NEW_DESTINATION_BYTES,
                            "first_seen": first_seen,
                            "age_seconds": round(now - first_seen, 2),
                        },
                        f"newdest:{process}:{destination}",
                        NEW_DESTINATION_COOLDOWN_SECONDS,
                        system_idle,
                        upload_ratio=upload_ratio,
                    )


def run_analysis_loop():
    """Run alert analysis continuously at the existing five-second interval."""
    print("[analyze] Analysis loop started.")

    while True:
        try:
            analyze_flows()
        except Exception as error:
            print(f"[analyze] Analysis error: {error}")
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    print("Running Network Watch analysis...")
    try:
        run_analysis_loop()
    except KeyboardInterrupt:
        print("Analysis stopped.")
