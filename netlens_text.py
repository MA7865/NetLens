import html
import math
from datetime import datetime


def range_label(seconds):
    """Return a human-readable label for a selected duration."""
    seconds = int(seconds)
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    if seconds == 24 * 60 * 60:
        return "last 24 hours"
    if seconds > 24 * 60 * 60 and seconds % (24 * 60 * 60) == 0:
        days = seconds // (24 * 60 * 60)
        return "last {} days".format(days)
    if seconds >= 60 * 60:
        hours = seconds / (60 * 60)
        if hours == 1:
            return "last hour"
        return "last {:g} hours".format(hours)
    minutes = seconds / 60
    return "last {:g} minutes".format(minutes)


def _number(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _known(value):
    if value is None:
        return False
    text = str(value).strip()
    return bool(text) and text.lower() not in {"unknown", "n/a", "nan", "none", "null", "??"}


def headline(df_cur, df_prev, alerts, meta, enrich_status, page="home"):
    """Build escaped, evidence-only NetLens headlines from existing dashboard data."""
    del df_prev
    page = str(page).lower()
    now = datetime.now().timestamp()
    meta = meta if isinstance(meta, dict) else {}

    if page == "alerts":
        count = 0 if alerts is None else len(alerts)
        high = 0
        if count and hasattr(alerts, "severity"):
            high = int(alerts["severity"].astype(str).str.lower().eq("high").sum())
        line1 = "No alerts." if count == 0 else "{} alert{}.".format(count, "" if count == 1 else "s")
        line2 = "{} high.".format(high)
        sub = "Recent recorded alert evidence."
    elif page == "analytics":
        encrypted = None
        tracker_share = None
        line2_state = ""
        try:
            import stats
            encrypted = stats.encrypted_share(df_cur)
            tracker_share = stats.kpis(df_cur)["tracker_share"]["value"]
        except Exception:
            pass
        encrypted_pct = "n/a" if encrypted is None else "{:.0f}%".format(100 * encrypted)
        tracker_pct = "n/a" if tracker_share is None else "{:.0f}%".format(100 * tracker_share)
        line1 = "{} encrypted.".format(encrypted_pct)
        line2 = "{} tracker traffic.".format(tracker_pct)
        sub = "Observed traffic on classified ports and destinations."
    else:
        empty = df_cur is None or getattr(df_cur, "empty", True)
        last_packet = _number(meta.get("last_packet_ts"))
        has_flows = not empty

        if not has_flows:
            line1 = "Waiting for traffic."
            line2 = ""
            sub = "Start the backend as Administrator, then use the internet for a minute."
            return {"line1": html.escape(line1), "line2": "", "line2_state": "", "sub": html.escape(sub)}

        if last_packet is not None and now - last_packet > 15:
            seconds = max(0, int(now - last_packet))
            line1 = "Capture stalled."
            line2 = ""
            sub = "No packets for {} s. Check that run_backend.py is running as Administrator.".format(seconds)
            return {"line1": html.escape(line1), "line2": "", "line2_state": "", "sub": html.escape(sub)}

        destinations = set()
        if "dst_ip" in df_cur:
            destinations = {str(v) for v in df_cur["dst_ip"].dropna() if _known(v)}
        count = len(destinations)
        line1 = "1 destination." if count == 1 else "{} destinations.".format(f"{count:,}")

        classified_share = None
        trackers = 0
        if "is_tracker" in df_cur:
            tracker_values = df_cur["is_tracker"]
            positive = tracker_values.notna()
            classified_share = float(tracker_values[positive].isin([0, 1]).mean()) if positive.any() else 0.0
            trackers = int(tracker_values.eq(1).sum())

        online = isinstance(enrich_status, dict) and enrich_status.get("online") is True
        if classified_share is not None and classified_share < 0.8 and online:
            line2 = "Checking trackers..."
            line2_state = "muted"
        elif trackers == 0:
            line2 = "Zero trackers."
            line2_state = "charcoal"
        else:
            line2 = "1 known tracker." if trackers == 1 else "{} known trackers.".format(trackers)
            line2_state = "orange"

        top_process = None
        unknown_share = 0.0
        if "process" in df_cur and "total" in df_cur:
            known = df_cur["process"].map(_known)
            known_total = df_cur.loc[known, "total"].fillna(0).sum()
            total = df_cur["total"].fillna(0).sum()
            unknown_share = 0.0 if total <= 0 else max(0.0, 1.0 - (known_total / total))
            if known_total > 0:
                top_process = df_cur.loc[known].groupby("process")["total"].sum().sort_values(ascending=False).index[0]
        if unknown_share > 0.5:
            sub = "Most traffic could not be matched to an application."
        elif top_process:
            sub = "{} is your busiest application.".format(str(top_process))
        else:
            sub = "Waiting for application attribution."

    return {
        "line1": html.escape(line1),
        "line2": html.escape(line2),
        "line2_state": line2_state if page == "home" else ("orange" if (page == "alerts" and high > 0) else ""),
        "sub": html.escape(sub),
    }
