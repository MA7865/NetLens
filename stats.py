"""Pure shared calculations for NetWatch dashboard data."""
import html
import time
from datetime import datetime

import pandas as pd

import store


_UNKNOWN_TEXT = {"", "n/a", "na", "nan", "none", "null", "unknown", "??"}
_SERVICE_PORTS = {
    53: "DNS",
    80: "HTTP",
    443: "HTTPS",
    123: "NTP",
    22: "SSH",
    5353: "mDNS",
}
_PRIVACY_COLUMNS = [
    "process", "score", "grade", "parts", "unclassified_bytes",
    "total_bytes", "destinations",
]
_RISK_COLUMNS = [
    "dest", "ip", "country", "category", "risk", "bytes_up",
    "bytes_down", "reasons",
]


def _column(frame, name, dtype="object"):
    """Returns a frame column or a missing-value series with the same index."""
    if name in frame:
        return frame[name]
    return pd.Series(index=frame.index, dtype=dtype)


def prep(df, tz=None):
    """Copy captured flow data and add normalized, shared dashboard columns."""
    frame = df.copy() if isinstance(df, pd.DataFrame) else pd.DataFrame()
    frame["bytes_up"] = pd.to_numeric(_column(frame, "bytes_up"), errors="coerce")
    frame["bytes_down"] = pd.to_numeric(_column(frame, "bytes_down"), errors="coerce")
    frame["is_tracker"] = pd.to_numeric(_column(frame, "is_tracker"), errors="coerce")
    frame["total"] = frame["bytes_up"] + frame["bytes_down"]

    zone = tz if tz is not None else datetime.now().astimezone().tzinfo
    timestamps = pd.to_datetime(
        _column(frame, "window_start", "float64"),
        unit="s",
        utc=True,
        errors="coerce",
    )
    frame["time"] = timestamps.dt.tz_convert(zone)

    domains = _column(frame, "domain").astype("string")
    ips = _column(frame, "dst_ip")
    valid_domain = (
        domains.notna()
        & ~domains.str.strip().str.lower().isin(_UNKNOWN_TEXT)
    )
    frame["dest"] = domains.where(valid_domain, ips)

    ports = pd.to_numeric(_column(frame, "dst_port"), errors="coerce")
    protocols = _column(frame, "proto").fillna("Unknown").astype(str).str.upper()
    services = pd.Series(index=frame.index, dtype="object")
    for port, label in _SERVICE_PORTS.items():
        services.loc[ports == port] = label
    services.loc[(ports == 443) & (protocols == "UDP")] = "QUIC"
    services.loc[protocols == "ICMP"] = "ICMP"
    frame["service"] = services.fillna("Other " + protocols)
    frame["encrypted"] = ports.eq(443).astype("boolean").mask(ports.isna(), pd.NA)
    frame["klass"] = frame["is_tracker"].map(
        {1: "Tracker", 0: "Normal"}
    ).fillna("Unclassified")

    categories = _column(frame, "category").astype("string")
    missing_category = (
        categories.isna()
        | categories.str.strip().str.lower().isin(_UNKNOWN_TEXT)
    )
    frame["category"] = categories.mask(missing_category, "Unclassified").astype(str)
    return frame


def _traffic(df):
    """Returns normalized flows and per-row byte series."""
    frame = prep(df)
    up = frame["bytes_up"]
    down = frame["bytes_down"]
    total = frame["total"]
    return frame, up, down, total, total.notna()


def _sum(series):
    values = pd.to_numeric(series, errors="coerce").dropna()
    return float(values.sum()) if not values.empty else None


def _text_valid(series):
    values = series.fillna("").astype(str).str.strip()
    return ~values.str.lower().isin(_UNKNOWN_TEXT)


def _country_columns(frame):
    codes = _column(frame, "country_code").fillna("").astype(str).str.strip().str.upper()
    names = _column(frame, "country").fillna("").astype(str).str.strip().str.upper()
    known_codes = ~codes.str.lower().isin(_UNKNOWN_TEXT)
    known_names = ~names.str.lower().isin(_UNKNOWN_TEXT)
    return codes, names, known_codes | known_names


def kpis(cur, prev=None):
    """Return current and previous period KPI values; unavailable evidence is None."""
    names = (
        "up", "down", "total", "apps", "destinations", "tracker_bytes",
        "tracker_share", "peak_rate", "upload_download_ratio",
    )

    def snapshot(flows):
        values = dict.fromkeys(names)
        if not isinstance(flows, pd.DataFrame) or flows.empty:
            return values

        frame, up, down, total, valid = _traffic(flows)
        values["up"] = _sum(up[valid])
        values["down"] = _sum(down[valid])
        values["total"] = _sum(total[valid])

        if "process" in frame:
            processes = frame["process"]
            known_processes = _text_valid(processes)
            if known_processes.any():
                values["apps"] = int(processes[known_processes].nunique())
        if "dst_ip" in frame:
            ips = frame["dst_ip"]
            valid_ips = ips.notna() & _text_valid(ips)
            if valid_ips.any():
                values["destinations"] = int(ips[valid_ips].nunique())

        denominator = values["total"]
        if denominator is not None and denominator > 0:
            classification = frame["is_tracker"].isin([0, 1])
            positive_bytes = valid & (total > 0)
            if positive_bytes.any() and bool(classification[positive_bytes].all()):
                tracker_bytes = _sum(total[frame["is_tracker"] == 1]) or 0.0
                values["tracker_bytes"] = tracker_bytes
                values["tracker_share"] = tracker_bytes / denominator

            if "window_start" in frame:
                window = pd.to_numeric(frame["window_start"], errors="coerce")
                per_window = total[valid].groupby(window[valid]).sum(min_count=1).dropna()
                if not per_window.empty:
                    values["peak_rate"] = float(per_window.max()) / 5
            if values["up"] is not None and values["down"] is not None and values["down"] > 0:
                values["upload_download_ratio"] = values["up"] / values["down"]
        return values

    current_values = snapshot(cur)
    previous_values = snapshot(prev)
    return {
        name: {
            "value": current_values[name],
            "previous": previous_values[name],
        }
        for name in names
    }


def attribution_coverage(df):
    """Return the percentage of observed bytes attributed to a named process."""
    if not isinstance(df, pd.DataFrame) or df.empty or "process" not in df:
        return None
    frame, _, _, total, valid = _traffic(df)
    denominator = _sum(total[valid])
    if denominator is None or denominator <= 0:
        return None
    names = frame["process"].fillna("unknown").astype(str).str.strip().str.lower()
    attributed = ~names.isin(_UNKNOWN_TEXT)
    return 100 * (_sum(total[valid & attributed]) or 0.0) / denominator


def _port_share(df, port):
    if not isinstance(df, pd.DataFrame) or df.empty or "dst_port" not in df:
        return None
    frame, _, _, total, valid = _traffic(df)
    denominator = _sum(total[valid])
    if denominator is None or denominator <= 0:
        return None
    ports = pd.to_numeric(frame["dst_port"], errors="coerce")
    if bool((valid & (total > 0) & ports.isna()).any()):
        return None
    return (_sum(total[valid & (ports == port)]) or 0.0) / denominator


def encrypted_share(df):
    """Return port-443 bytes divided by all observed bytes, as a 0-1 share."""
    return _port_share(df, 443)


def unencrypted_share(df):
    """Return port-80 bytes divided by all observed bytes, as a 0-1 share."""
    return _port_share(df, 80)


def domestic_share(df, home_country=None):
    """Return home-country bytes divided by bytes with known locations, as a 0-1 share."""
    if home_country is None:
        import enrich
        home_country = enrich.home_country()
    if not home_country or not isinstance(df, pd.DataFrame) or df.empty:
        return None

    frame, _, _, total, valid = _traffic(df)
    codes, countries, known_locations = _country_columns(frame)
    known_countries = (
        known_locations
        & (codes != "LAN")
        & (countries != "LAN")
    )
    denominator = _sum(total[valid & known_countries])
    if denominator is None or denominator <= 0:
        return None
    home = str(home_country).strip().upper()
    domestic = (codes == home) | (countries == home)
    return (_sum(total[valid & known_countries & domestic]) or 0.0) / denominator


def tracker_share_by_category(df):
    """Return tracker bytes by category and each category's share of total traffic."""
    columns = ["category", "bytes", "share"]
    if not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame(columns=columns)
    frame, _, _, total, valid = _traffic(df)
    tracker = valid & (frame["is_tracker"] == 1)
    denominator = _sum(total[valid])
    if denominator is None or denominator <= 0 or not tracker.any():
        return pd.DataFrame(columns=columns)
    grouped = (
        pd.DataFrame({"category": frame["category"], "bytes": total})
        .loc[tracker]
        .groupby("category", dropna=False)["bytes"]
        .sum()
        .sort_values(ascending=False)
    )
    return pd.DataFrame({
        "category": grouped.index.astype(str),
        "bytes": grouped.values,
        "share": grouped.values / denominator,
    })


def upload_ratio_by_app(df):
    """Return per-application upload/download ratios, ordered by traffic volume."""
    columns = ["process", "bytes_up", "bytes_down", "upload_download_ratio"]
    if not isinstance(df, pd.DataFrame) or df.empty or "process" not in df:
        return pd.DataFrame(columns=columns)
    frame, up, down, total, valid = _traffic(df)
    working = pd.DataFrame({
        "process": frame["process"].fillna("unknown").astype(str),
        "bytes_up": up,
        "bytes_down": down,
        "total": total,
    }).loc[valid]
    if working.empty:
        return pd.DataFrame(columns=columns)
    grouped = working.groupby("process", dropna=False).agg(
        bytes_up=("bytes_up", "sum"),
        bytes_down=("bytes_down", "sum"),
        total=("total", "sum"),
    )
    grouped["upload_download_ratio"] = (
        grouped["bytes_up"] / grouped["bytes_down"].where(grouped["bytes_down"] > 0)
    )
    return (
        grouped.sort_values("total", ascending=False)
        .drop(columns="total")
        .reset_index()[columns]
    )


def new_destinations(since_seconds):
    """Return hosts first observed within the requested interval."""
    return store.get_new_destinations(since_seconds)


def hourly_heatmap():
    """Return a top-eight application-by-local-hour byte matrix from rollups and live flows."""
    zone = datetime.now().astimezone().tzinfo
    records = []
    historical = store.get_usage_hourly()
    if isinstance(historical, pd.DataFrame) and not historical.empty:
        hourly = historical.copy()
        hourly["hour"] = pd.to_datetime(
            hourly["hour_start"], unit="s", utc=True, errors="coerce"
        ).dt.tz_convert(zone).dt.hour
        hourly["bytes"] = (
            pd.to_numeric(hourly["bytes_up"], errors="coerce")
            + pd.to_numeric(hourly["bytes_down"], errors="coerce")
        )
        records.append(hourly[["process", "hour", "bytes"]])

    now = time.time()
    current_hour_start = int(now // 3600) * 3600
    current = store.get_flows(since_seconds=3600)
    if isinstance(current, pd.DataFrame) and not current.empty:
        frame = prep(current, tz=zone)
        starts = pd.to_numeric(frame["window_start"], errors="coerce")
        frame = frame.loc[starts >= current_hour_start].copy()
        if not frame.empty:
            frame["hour"] = frame["time"].dt.hour
            frame["process"] = frame["process"].fillna("unknown").astype(str)
            records.append(frame[["process", "hour", "total"]].rename(
                columns={"total": "bytes"}
            ))

    matrix_columns = pd.Index(range(24), name="hour")
    if not records:
        return pd.DataFrame(
            index=pd.Index([], name="process"),
            columns=matrix_columns,
            dtype="float64",
        )
    combined = pd.concat(records, ignore_index=True)
    combined["bytes"] = pd.to_numeric(combined["bytes"], errors="coerce")
    combined = combined.dropna(subset=["process", "hour", "bytes"])
    if combined.empty:
        return pd.DataFrame(
            index=pd.Index([], name="process"),
            columns=matrix_columns,
            dtype="float64",
        )
    totals = combined.groupby("process")["bytes"].sum().nlargest(8)
    matrix = combined[combined["process"].isin(totals.index)].pivot_table(
        index="process",
        columns="hour",
        values="bytes",
        aggfunc="sum",
    )
    return matrix.reindex(index=totals.index, columns=matrix_columns)


def dns_summary(since_seconds):
    """Return observed DNS query and unique-domain counts, or (None, None) without rows."""
    queries, domains = store.get_dns_counts(since_seconds)
    if queries <= 0:
        return None, None
    return queries, domains


def risk_score(severity, is_tracker=False, upload_ratio=None, idle=False):
    """Score = severity base (info 3, warn 5, high 7), +1 tracker,
    +1 when upload_ratio >5 (more than 5x the app's recent average),
    +1 idle, capped at 10.
    """
    base = {"info": 3, "warn": 5, "high": 7}.get(str(severity).lower(), 3)
    ratio = pd.to_numeric(pd.Series([upload_ratio]), errors="coerce").iloc[0]
    idle_flag = pd.notna(idle) and bool(idle)
    return min(
        10,
        base
        + int(bool(is_tracker))
        + int(pd.notna(ratio) and ratio > 5)
        + int(idle_flag),
    )


def _format_bytes(value):
    """Format byte totals as concise human-readable sizes."""
    amount = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(amount) < 1024 or unit == "TB":
            return f"{amount:.0f} {unit}" if unit == "B" else f"{amount:.1f} {unit}"
        amount /= 1024


def _escape(value):
    return html.escape(str(value), quote=True)


def _tracker_status(frame, total):
    """Return a data-backed tracker summary, or a classification-waiting sentence."""
    positive = total.notna() & (total > 0)
    known = frame["is_tracker"].isin([0, 1])
    if not positive.any() or not bool(known[positive].all()):
        return "Tracker status is incomplete; tracker totals are n/a."
    tracker_bytes = _sum(total[frame["is_tracker"] == 1])
    if not tracker_bytes:
        return "No known tracker traffic was observed."
    denominator = _sum(total[positive])
    share = 100 * tracker_bytes / denominator
    return f"Known trackers carried {share:.1f}% of observed bytes."


def insights(df, prev=None, alerts=None, page="home"):
    """Build 3-4 evidence-based, HTML-safe insight sentences for a dashboard page."""
    if isinstance(prev, str):
        legacy_window = prev
        prev = None
    else:
        legacy_window = "this window"
    if not isinstance(df, pd.DataFrame) or df.empty:
        return ["Waiting for captured traffic in this window."]

    frame, _, _, total, valid = _traffic(df)
    denominator = _sum(total[valid])
    if denominator is None or denominator <= 0:
        return ["Traffic records are present, but byte totals are not available yet."]
    label = _escape(legacy_window)
    lines = []
    page_name = str(page).lower()

    if page_name == "alerts":
        if isinstance(alerts, pd.DataFrame):
            if alerts.empty:
                lines.append("None detected in this window.")
            else:
                risk = pd.to_numeric(_column(alerts, "risk"), errors="coerce")
                severity = _column(alerts, "severity").fillna("").astype(str).str.lower()
                high_count = int(((risk >= 7) | severity.isin(["high", "critical"])).sum())
                alert_count = len(alerts)
                alert_label = "alert" if alert_count == 1 else "alerts"
                alert_verb = "was" if alert_count == 1 else "were"
                lines.append(
                    f"{alert_count} {alert_label} {alert_verb} recorded; "
                    f"{high_count} had high risk."
                )
                if "destination" in alerts and risk.notna().any():
                    top = alerts.assign(_risk=risk).sort_values(
                        "_risk", ascending=False
                    ).iloc[0]
                    destination = top.get("domain")
                    if destination is None or pd.isna(destination) or not str(destination).strip():
                        destination = top.get("destination")
                    if pd.notna(destination):
                        lines.append(
                            f"Highest recorded destination risk was "
                            f"{int(top['_risk'])}/10 for <b>{_escape(destination)}</b>."
                        )
        elif alerts is None:
            lines.append("Alert history is n/a, waiting for recorded alerts.")

    if page_name == "analytics":
        if "proto" in frame:
            protocol_bytes = total[valid].groupby(frame.loc[valid, "proto"]).sum()
            if not protocol_bytes.empty:
                protocol = str(protocol_bytes.idxmax())
                share = 100 * float(protocol_bytes.max()) / denominator
                lines.append(f"<b>{_escape(protocol)}</b> carried {share:.1f}% of observed bytes.")
        enc = encrypted_share(frame)
        http = unencrypted_share(frame)
        if enc is not None:
            lines.append(f"Port 443 carried {100 * enc:.1f}% of observed bytes.")
        if http is not None:
            lines.append(f"Port 80 carried {100 * http:.1f}% of observed bytes.")
    else:
        if "process" in frame:
            process_names = frame["process"].fillna("unknown").astype(str)
            app_bytes = total[valid].groupby(process_names[valid]).sum()
            if not app_bytes.empty:
                app = str(app_bytes.idxmax())
                app_mask = process_names == app
                destinations = None
                if "dst_ip" in frame:
                    app_destinations = frame.loc[app_mask, "dst_ip"]
                    known_destinations = (
                        app_destinations.notna() & _text_valid(app_destinations)
                    )
                    if known_destinations.any():
                        destinations = int(app_destinations[known_destinations].nunique())
                moved = _format_bytes(float(app_bytes.max()))
                if destinations is None:
                    lines.append(
                        f"<b>{_escape(app)}</b> moved {moved} in {label}."
                    )
                else:
                    lines.append(
                        f"<b>{_escape(app)}</b> moved {moved} across "
                        f"{destinations} destinations in {label}."
                    )

    lines.append(_tracker_status(frame, total))

    positive = total[valid & (total > 0)]
    if not positive.empty:
        largest_index = positive.idxmax()
        largest_bytes = float(positive.loc[largest_index])
        largest_share = largest_bytes / denominator
        if largest_share > 0.8:
            destination = frame.loc[largest_index, "dest"]
            label_text = destination if pd.notna(destination) else "an unlabelled destination"
            lines.append(
                f"One flow to <b>{_escape(label_text)}</b> accounts for "
                f"{largest_share:.0%} of captured bytes."
            )
        else:
            destination_count = None
            if "dst_ip" in frame:
                observed_destinations = frame.loc[valid, "dst_ip"]
                known_destinations = (
                    observed_destinations.notna()
                    & _text_valid(observed_destinations)
                )
                if known_destinations.any():
                    destination_count = int(
                        observed_destinations[known_destinations].nunique()
                    )
            if destination_count is None:
                lines.append("Destination count is n/a, waiting for destination data.")
            else:
                lines.append(f"Observed traffic spanned {destination_count} destinations.")

    if page_name == "alerts" and isinstance(alerts, pd.DataFrame) and not alerts.empty:
        process_names = _column(alerts, "process")
        if process_names.notna().any():
            lines.append(
                f"Most alert activity involved <b>{_escape(process_names.value_counts().index[0])}</b>."
            )
    elif page_name == "analytics":
        if "service" in frame:
            by_service = total[valid].groupby(frame.loc[valid, "service"]).sum()
            if not by_service.empty:
                service = str(by_service.idxmax())
                lines.append(
                    f"<b>{_escape(service)}</b> was the busiest observed service."
                )

    if isinstance(prev, pd.DataFrame) and not prev.empty:
        previous_total = _sum(prep(prev)["total"])
        if previous_total is not None and previous_total > 0:
            change = 100 * (denominator - previous_total) / previous_total
            direction = "rose" if change > 0 else "fell" if change < 0 else "was unchanged"
            lines.append(
                f"Captured bytes {direction} by {abs(change):.1f}% versus the previous window."
            )
    return lines[:4]


def _privacy_calculation(df, allow_unclassified=False):
    """Calculate privacy score and its component shares from evidence-complete bytes."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        return None
    frame, _, _, total, valid = _traffic(df)
    denominator = _sum(total[valid])
    if denominator is None or denominator <= 0:
        return None
    positive = valid & (total > 0)
    required = {"is_tracker", "dst_port", "process"}
    if not required.issubset(frame.columns):
        return None

    classification = frame["is_tracker"].isin([0, 1])
    excluded_bytes = _sum(total[positive & ~classification]) or 0.0
    if not allow_unclassified and bool((positive & ~classification).any()):
        return None
    tracker_denominator = denominator
    if allow_unclassified:
        tracker_denominator = _sum(total[positive & classification])
        if tracker_denominator is None or tracker_denominator <= 0:
            return None
    tracker_bytes = _sum(total[positive & (frame["is_tracker"] == 1)]) or 0.0
    tracker_fraction = tracker_bytes / tracker_denominator

    ports = pd.to_numeric(frame["dst_port"], errors="coerce")
    if bool((positive & ports.isna()).any()):
        return None
    unencrypted_fraction = (
        _sum(total[positive & (ports == 80)]) or 0.0
    ) / denominator

    codes, countries, known_locations = _country_columns(frame)
    if bool((positive & ~known_locations).any()):
        return None
    location_values = codes.where(
        ~codes.str.lower().isin(_UNKNOWN_TEXT),
        countries,
    )
    public_countries = location_values[positive & known_locations]
    public_countries = public_countries[~public_countries.isin(["LAN", "??"])]
    country_count = int(public_countries.nunique())
    country_penalty = min(max(country_count - 3, 0) * 2, 15)

    processes = frame["process"].fillna("unknown").astype(str).str.strip().str.lower()
    unattributed = processes.isin(_UNKNOWN_TEXT)
    unattributed_fraction = (
        _sum(total[positive & unattributed]) or 0.0
    ) / denominator

    tracker_penalty = 40 * tracker_fraction
    unencrypted_penalty = 15 * unencrypted_fraction
    unattributed_penalty = 15 * unattributed_fraction
    score = round(max(
        0.0,
        100 - tracker_penalty - unencrypted_penalty
        - country_penalty - unattributed_penalty,
    ), 1)
    parts = {
        "tracker_share": tracker_fraction,
        "tracker_penalty": tracker_penalty,
        "unencrypted_share": unencrypted_fraction,
        "unencrypted_penalty": unencrypted_penalty,
        "countries": country_count,
        "country_penalty": country_penalty,
        "unattributed_share": unattributed_fraction,
        "unattributed_penalty": unattributed_penalty,
        "unclassified_bytes_excluded": excluded_bytes,
    }
    return {
        "score": score,
        "grade": privacy_grade(score),
        "parts": parts,
        "unclassified_bytes": excluded_bytes,
        "total_bytes": denominator,
    }


def privacy_score(df):
    """Apply the documented privacy formula; return None until required data is classified."""
    return _privacy_calculation(df)


def app_privacy(df):
    """Return up to 15 app scores, excluding unclassified bytes from tracker share."""
    columns = _PRIVACY_COLUMNS
    if not isinstance(df, pd.DataFrame) or df.empty or "process" not in df:
        return pd.DataFrame(columns=columns)
    frame, _, _, _, valid = _traffic(df)
    frame = frame.loc[valid].copy()
    frame["_process_name"] = frame["process"].fillna("unknown").astype(str)
    rows = []
    app_totals = frame.groupby("_process_name")["total"].sum().sort_values(
        ascending=False
    )
    for process, total_bytes in app_totals.items():
        if total_bytes < 10 * 1024:
            continue
        app_frame = frame[frame["_process_name"] == process]
        result = _privacy_calculation(app_frame, allow_unclassified=True)
        rows.append({
            "process": process,
            "score": result["score"] if result else None,
            "grade": result["grade"] if result else None,
            "parts": result["parts"] if result else None,
            "unclassified_bytes": result["unclassified_bytes"] if result else (
                _sum(
                    app_frame.loc[
                        app_frame["is_tracker"].isna(), "total"
                    ]
                ) if "is_tracker" in app_frame else None
            ),
            "total_bytes": float(total_bytes),
            "destinations": (
                int(app_frame.loc[
                    app_frame["dst_ip"].notna() & _text_valid(app_frame["dst_ip"]),
                    "dst_ip",
                ].nunique())
                if "dst_ip" in app_frame
                and (
                    app_frame["dst_ip"].notna() & _text_valid(app_frame["dst_ip"])
                ).any()
                else None
            ),
        })
        if len(rows) == 15:
            break
    return pd.DataFrame(rows, columns=columns)


def privacy_grade(score):
    """Map a privacy score, or score result, to its letter grade."""
    if isinstance(score, dict):
        score = score.get("score")
    if score is None or pd.isna(score):
        return None
    if score >= 90:
        return "A"
    if score >= 75:
        return "B"
    if score >= 60:
        return "C"
    if score >= 40:
        return "D"
    return "F"


def destination_risk(df, alerts):
    """Rank destination risk using tracker, upload, port, age, and recorded alert evidence."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame(columns=_RISK_COLUMNS)
    frame, up, down, _, valid = _traffic(df)
    if "dst_ip" not in frame:
        return pd.DataFrame(columns=_RISK_COLUMNS)
    valid_ip = frame["dst_ip"].notna() & _text_valid(frame["dst_ip"])
    frame = frame.loc[valid & valid_ip].copy()
    if frame.empty:
        return pd.DataFrame(columns=_RISK_COLUMNS)
    frame["_up"] = up.loc[frame.index]
    frame["_down"] = down.loc[frame.index]
    frame["_port"] = pd.to_numeric(frame["dst_port"], errors="coerce")
    frame["_tracker"] = frame["is_tracker"]
    frame["_first_seen"] = pd.to_numeric(
        _column(frame, "first_seen"), errors="coerce"
    )

    alert_risks = {}
    if isinstance(alerts, pd.DataFrame) and not alerts.empty and "risk" in alerts:
        for alert in alerts.to_dict("records"):
            risk = pd.to_numeric(pd.Series([alert.get("risk")]), errors="coerce").iloc[0]
            if pd.isna(risk):
                continue
            for field in ("destination", "domain"):
                key = alert.get(field)
                if key is not None and not pd.isna(key):
                    key = str(key).strip().lower()
                    if key and key not in _UNKNOWN_TEXT:
                        alert_risks[key] = max(alert_risks.get(key, 0), min(10, int(risk)))

    now = time.time()
    rows = []
    for ip, group in frame.groupby("dst_ip", sort=False):
        bytes_up = _sum(group["_up"]) or 0.0
        bytes_down = _sum(group["_down"]) or 0.0
        bytes_total = bytes_up + bytes_down
        category = next(
            (
                str(value) for value in group["category"]
                if str(value).lower() != "unclassified"
            ),
            "Unclassified",
        )
        country_values = group["country"].dropna() if "country" in group else pd.Series(dtype=object)
        country = next(
            (str(value) for value in country_values if str(value).strip().lower() not in _UNKNOWN_TEXT),
            None,
        )
        domain_values = group["dest"].dropna()
        destination = next(
            (str(value) for value in domain_values if str(value).strip().lower() not in _UNKNOWN_TEXT),
            str(ip),
        )
        reasons = []
        score = 1
        if bool((group["_tracker"] == 1).any()):
            score += 3
            reason = "known tracker"
            if category.lower() in ("advertising", "telemetry"):
                score += 1
                reason += f" ({category})"
            reasons.append(reason)
        if bytes_up >= 1024 * 1024 and bytes_total > 0 and bytes_up / bytes_total > 0.8:
            score += 1
            reasons.append("mostly upload (>1 MB)")
        if bool((group["_port"] == 80).any()):
            score += 1
            reasons.append("port 80")
        first_seen_values = group["_first_seen"].dropna()
        first_seen = float(first_seen_values.min()) if not first_seen_values.empty else None
        if first_seen is not None and now - 3600 <= first_seen <= now:
            score += 1
            reasons.append("first seen in the last hour")

        score = min(10, score)
        alert_risk = max(
            alert_risks.get(str(ip).strip().lower(), 0),
            alert_risks.get(str(destination).strip().lower(), 0),
        )
        if alert_risk:
            score = max(score, alert_risk)
            reasons.append(f"recorded alert risk {alert_risk}")
        rows.append({
            "dest": destination,
            "ip": str(ip),
            "country": country,
            "category": category,
            "risk": min(10, score),
            "bytes_up": bytes_up,
            "bytes_down": bytes_down,
            "reasons": reasons,
            "_bytes": bytes_total,
        })
    result = pd.DataFrame(rows)
    return (
        result.sort_values(["risk", "_bytes"], ascending=[False, False])
        .drop(columns="_bytes")
        .reset_index(drop=True)[_RISK_COLUMNS]
    )


def make_pdf_report(lines):
    """Creates a small one-page PDF containing the supplied live report lines."""
    safe_lines = []
    for line in lines[:48]:
        text = str(line).replace("\r", " ").replace("\n", " ")
        text = text.encode("ascii", "replace").decode("ascii")[:110]
        text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        safe_lines.append(f"({text}) Tj T*")
    if not safe_lines:
        safe_lines = ["(No report data available.) Tj T*"]

    commands = "BT /F1 10 Tf 50 760 Td 14 TL " + " ".join(safe_lines) + " ET"
    stream = commands.encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n"
        + stream + b"\nendstream",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode("ascii"))
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")
    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)
