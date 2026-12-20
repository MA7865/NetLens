"""Home dashboard view for NetWatch."""
import math
import time
from datetime import datetime

import pandas as pd
import plotly.express as px
import streamlit as st

import enrich
import stats
import store
import ui


WINDOWS = {
    "5 min": 5 * 60,
    "15 min": 15 * 60,
    "1 hour": 60 * 60,
    "6 hours": 6 * 60 * 60,
    "24 hours": 24 * 60 * 60,
}
BUCKET_SECONDS = {
    5 * 60: 10,
    15 * 60: 30,
    60 * 60: 60,
    6 * 60 * 60: 5 * 60,
    24 * 60 * 60: 15 * 60,
}
BULK_FLOW_BYTES = 10 * 1024 * 1024
ALERT_QUERY_LIMIT = 10000
CAPTURE_STALL_SECONDS = 15
_MISSING_TEXT = {"", "??", "n/a", "na", "nan", "none", "null", "unknown", "<na>"}


def _known_text(value):
    """Return whether a location or process label carries useful information."""
    if value is None or pd.isna(value):
        return False
    return str(value).strip().lower() not in _MISSING_TEXT


def _number(value):
    """Return a finite number or None for absent status metadata."""
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _delta(current, previous, period, higher_is_bad=None):
    """Show a real comparison, or explain why previous-period data is missing."""
    if current is None or previous is None:
        return '<div class="nw-delta">n/a, waiting for prior-period data</div>'
    return ui.delta(current, previous, period, higher_is_bad=higher_is_bad)


def _bucket_frame(frame, bucket_seconds):
    """Copy flow rows with a stable numeric bucket for sparklines."""
    if frame.empty or "window_start" not in frame:
        return frame.assign(_spark_bucket=pd.Series(dtype="int64"))
    timestamps = pd.to_numeric(frame["window_start"], errors="coerce")
    valid = timestamps.notna()
    result = frame.loc[valid].copy()
    result["_spark_bucket"] = (
        timestamps.loc[valid] // bucket_seconds
    ).astype("int64").to_numpy()
    return result


def _sum_spark(groups, column):
    if column not in groups.obj:
        return []
    values = groups[column].sum(min_count=1).dropna()
    return values.astype(float).tolist()


def _distinct_spark(groups, column):
    if column not in groups.obj:
        return []
    values = []
    for _, group in groups:
        known = group[column].map(_known_text)
        if known.any():
            values.append(int(group.loc[known, column].nunique()))
    return values


def _tracker_spark(groups):
    values = []
    for _, group in groups:
        total = pd.to_numeric(group["total"], errors="coerce")
        positive = total.notna() & (total > 0)
        if not positive.any():
            continue
        classified = group["is_tracker"].isin([0, 1])
        if not bool(classified[positive].all()):
            return []
        denominator = float(total[positive].sum())
        tracker_bytes = float(total[positive & (group["is_tracker"] == 1)].sum())
        values.append(100 * tracker_bytes / denominator)
    return values


def _alert_spark(alerts, bucket_seconds):
    if alerts.empty or "ts" not in alerts:
        return []
    timestamps = pd.to_numeric(alerts["ts"], errors="coerce")
    valid = timestamps.notna()
    if not valid.any():
        return []
    buckets = (timestamps.loc[valid] // bucket_seconds).astype("int64")
    return alerts.loc[valid].groupby(buckets).size().astype(float).tolist()


def _alert_windows(start_ts, end_ts, previous_start):
    """Return exact current and preceding alert sets from the retained alert history."""
    retained = store.get_alerts(limit=ALERT_QUERY_LIMIT, since=previous_start)
    if retained.empty or "ts" not in retained:
        return retained, retained
    timestamps = pd.to_numeric(retained["ts"], errors="coerce")
    current_mask = (timestamps >= start_ts) & (timestamps < end_ts)
    previous_mask = (timestamps >= previous_start) & (timestamps < start_ts)
    return retained.loc[current_mask].copy(), retained.loc[previous_mask].copy()


def _country_totals(frame):
    """Summarize observed bytes by the best available country label."""
    if frame.empty or "dst_ip" not in frame:
        return pd.DataFrame(columns=["place", "country_code", "bytes"])

    records = []
    for _, group in frame.groupby("dst_ip", dropna=True):
        if "country" in group:
            names = group["country"]
            names = names[names.map(_known_text)]
        else:
            names = pd.Series(dtype=object)
        if "country_code" in group:
            codes = group["country_code"]
            codes = codes[codes.map(_known_text)]
        else:
            codes = pd.Series(dtype=object)

        country_name = str(names.iloc[0]) if not names.empty else None
        country_code = str(codes.iloc[0]).upper() if not codes.empty else None
        if country_name and country_name.upper() == "LAN":
            place = "Local network"
            country_code = None
        else:
            place = country_name or country_code
        if place is None:
            continue
        byte_total = pd.to_numeric(group["total"], errors="coerce").sum(min_count=1)
        if pd.notna(byte_total):
            records.append({
                "place": place,
                "country_code": country_code,
                "bytes": float(byte_total),
            })

    if not records:
        return pd.DataFrame(columns=["place", "country_code", "bytes"])
    return (
        pd.DataFrame(records)
        .groupby("place", as_index=False)
        .agg(bytes=("bytes", "sum"), country_code=("country_code", "first"))
        .sort_values("bytes", ascending=False)
    )


def _destination_coverage(frame):
    """Return location and tracker-classification coverage by distinct destination."""
    columns = ["located", "classified"]
    if frame.empty or "dst_ip" not in frame:
        return None, None
    ips = frame["dst_ip"]
    valid_ip = ips.map(_known_text)
    if not valid_ip.any():
        return None, None

    hosts = frame.loc[valid_ip].copy()
    if "country" in hosts:
        known_country = hosts["country"].map(_known_text)
    else:
        known_country = pd.Series(False, index=hosts.index)
    if "country_code" in hosts:
        known_code = hosts["country_code"].map(_known_text)
    else:
        known_code = pd.Series(False, index=hosts.index)
    hosts["_located"] = known_country | known_code
    if "is_tracker" in hosts:
        hosts["_classified"] = hosts["is_tracker"].isin([0, 1])
    else:
        hosts["_classified"] = False

    destinations = hosts.groupby("dst_ip", dropna=True).agg(
        located=("_located", "any"),
        classified=("_classified", "all"),
    )
    count = len(destinations)
    if count == 0:
        return None, None
    located_count = int(destinations["located"].sum())
    classified_count = int(destinations["classified"].sum())
    located = 100 * located_count / count if located_count else None
    classified = 100 * classified_count / count
    return located, classified


def _capture_state(now):
    """Read capture status and classify a stale packet stream."""
    meta = store.get_meta_all()
    running = _number(meta.get("capture_running"))
    if running is None:
        state = "n/a, waiting for capture status"
    elif running != 1:
        state = "Not running"
    else:
        last_packet = _number(meta.get("last_packet_ts"))
        if last_packet is None:
            last_packet = _number(meta.get("capture_started"))
        if last_packet is None:
            state = "n/a, waiting for packet timestamps"
        elif now - last_packet >= CAPTURE_STALL_SECONDS:
            state = "Stalled"
        else:
            state = "Running"
    return state, meta


def _status_row(label, value):
    return (
        "<div style='display:flex;justify-content:space-between;gap:12px;"
        "margin:8px 0'>"
        f"<span>{ui.esc(label)}</span><b>{ui.esc(value)}</b></div>"
    )


def _coverage_row(label, value, waiting, color, delta=None):
    if value is None:
        return (
            f"<div style='margin:12px 0 4px'>{ui.esc(label)}"
            f"<b style='float:right'>{ui.esc('n/a, ' + waiting)}</b></div>"
        )
    value_text = ui.esc("{:.0f}%".format(value))
    content = (
        f"<div style='margin:12px 0 4px'>{ui.esc(label)}"
        f"<b style='float:right'>{value_text}</b></div>"
        f"{ui.bar(value, color, wide=True)}"
    )
    if delta:
        content += delta
    return content


def _render_status(current, previous, range_name, now, capture_state, capture_meta):
    """Render capture, enrichment, storage, and data-completeness status."""
    with st.container(border=True, key="nwcard_home_status"):
        ui.question(
            "Is capture and enrichment working?",
            "Capture status uses packet timestamps; coverage is measured from flows in this window.",
        )
        enrichment_status = enrich.status()
        backlog = enrich.enrich_backlog()

        packet_rate = _number(capture_meta.get("packets_per_second"))
        packet_total = _number(capture_meta.get("packets_total"))
        if packet_rate is None:
            packet_rate_text = "n/a, waiting for packet rate"
        elif packet_rate == 0 and packet_total == 0:
            packet_rate_text = "0 packets/s, waiting for the first packet"
        else:
            packet_rate_text = f"{packet_rate:.1f} packets/s"

        database_bytes = store.db_size_bytes()
        database_text = (
            ui.size(database_bytes)
            if database_bytes > 0
            else "n/a, waiting for database file"
        )
        backlog_text = (
            f"{int(backlog)} destinations waiting"
            if backlog is not None
            else "n/a, waiting for enrichment status"
        )
        online = enrichment_status.get("online")
        online_text = (
            "Online" if online is True else "Offline" if online is False
            else "n/a, waiting for enrichment status"
        )
        paused_until = _number(enrichment_status.get("paused_until"))
        if paused_until is not None and paused_until > now:
            paused_text = (
                "Paused until "
                + datetime.fromtimestamp(paused_until).astimezone().strftime("%H:%M")
            )
        elif "paused_until" not in enrichment_status:
            paused_text = "n/a, waiting for pause status"
        elif enrichment_status.get("paused_until") is None:
            paused_text = "Not paused"
        else:
            paused_text = "n/a, waiting for pause status"

        lookups = _number(enrichment_status.get("lookups_today"))
        daily_limit = _number(enrichment_status.get("daily_limit"))
        if lookups is not None and daily_limit is not None:
            lookup_text = f"{int(lookups)} of {int(daily_limit)} lookups today"
        else:
            lookup_text = "n/a, waiting for lookup status"

        left, right = st.columns(2)
        with left:
            rows = [
                _status_row("Capture", capture_state),
                _status_row("Packets per second", packet_rate_text),
                _status_row("Database size", database_text),
                _status_row("Enrichment backlog", backlog_text),
                _status_row("Enrichment online", online_text),
                _status_row("Lookups", lookup_text),
                _status_row("Enrichment pause", paused_text),
            ]
            error = capture_meta.get("capture_error")
            if _known_text(error):
                rows.append(_status_row("Capture error", str(error)))
            st.markdown("".join(rows), unsafe_allow_html=True)

        located, classified = _destination_coverage(current)
        coverage = stats.attribution_coverage(current)
        previous_coverage = stats.attribution_coverage(previous)
        with right:
            st.markdown(
                _coverage_row(
                    "Attribution coverage",
                    coverage,
                    "waiting for attributed bytes",
                    ui.TEAL if coverage is not None and coverage >= 90 else ui.AMBER,
                    _delta(
                        coverage,
                        previous_coverage,
                        f"previous {range_name}",
                        higher_is_bad=False,
                    ) if coverage is not None else None,
                )
                + _coverage_row(
                    "Destinations located",
                    located,
                    "waiting for enrichment",
                    ui.TEAL if located is not None and located >= 90 else ui.AMBER,
                )
                + _coverage_row(
                    "Destinations classified",
                    classified,
                    "waiting for classification",
                    ui.TEAL if classified is not None and classified >= 90 else ui.AMBER,
                ),
                unsafe_allow_html=True,
            )


def _render_country_card(frame):
    with st.container(border=True, key="nwcard_home_country"):
        ui.question(
            "Where is my data going?",
            "The top country is ranked by bytes with known location; locations are approximate.",
        )
        countries = _country_totals(frame)
        if countries.empty:
            ui.empty("n/a, waiting for destination enrichment.")
            return
        top = countries.iloc[0]
        flag = ui.flag(top["country_code"])
        total = float(countries["bytes"].sum())
        share = 100 * float(top["bytes"]) / total if total else None
        share_text = f" ({share:.1f}% of located bytes)" if share is not None else ""
        st.markdown(
            f"<div style='font-size:1.2rem;margin:14px 0'>"
            f"{flag} <b>{ui.esc(top['place'])}</b></div>"
            f"<div>{ui.esc(ui.human(top['bytes']))}{ui.esc(share_text)}</div>",
            unsafe_allow_html=True,
        )


def _render_tracker_card(frame):
    with st.container(border=True, key="nwcard_home_trackers"):
        ui.question(
            "Is anything tracking me?",
            "Only destinations already classified as trackers appear here.",
        )
        category_data = stats.tracker_share_by_category(frame)
        if category_data.empty:
            if frame.empty:
                ui.empty("n/a, waiting for captured traffic.")
                return
            positive = frame["total"].notna() & (frame["total"] > 0)
            known = frame["is_tracker"].isin([0, 1])
            if positive.any() and not bool(known[positive].all()):
                ui.empty("n/a, waiting for destination classification.")
            elif positive.any():
                ui.empty("None detected in this window.")
            else:
                ui.empty("n/a, waiting for byte totals.")
            return

        rows = []
        for item in category_data.itertuples():
            category = (
                item.category if item.category in ui.CATEGORY_COLOR
                else "Unclassified"
            )
            rows.append([
                ui.esc(category),
                ui.esc(ui.human(item.bytes)),
                ui.esc(f"{item.share * 100:.1f}%"),
            ])
        ui.table(["Category", "Bytes", "Share"], rows)


def _render_latest_high_alert(alerts):
    with st.container(border=True, key="nwcard_home_high_alert"):
        ui.question(
            "Is anything unusual?",
            "This is the most recent high-severity alert in the selected window.",
        )
        if alerts.empty:
            ui.empty("None detected in this window.")
            return
        severity = alerts["severity"].fillna("").astype(str).str.lower()
        high = alerts.loc[severity == "high"].copy()
        if high.empty:
            ui.empty("None detected in this window.")
            return
        high["_ts"] = pd.to_numeric(high["ts"], errors="coerce")
        high = high.sort_values("_ts", ascending=False)
        alert = high.iloc[0]
        process = alert.get("process")
        kind = alert.get("kind")
        message = alert.get("message")
        risk = _number(alert.get("risk"))
        risk_text = f"{int(risk)}/10" if risk is not None else "n/a, waiting for risk score"
        st.markdown(
            f"<b>{ui.esc(process if _known_text(process) else 'unknown application')}</b>"
            f" · {ui.esc(kind if _known_text(kind) else 'High alert')} "
            f"· Risk {ui.esc(risk_text)}<br>"
            f"{ui.esc(message if _known_text(message) else 'n/a, waiting for alert details')}",
            unsafe_allow_html=True,
        )


def _render_recent_alerts(alerts):
    ui.question(
        "What alerts were recorded?",
        "Severity and risk reflect recorded evidence; they do not mean traffic was blocked.",
    )
    if alerts.empty:
        ui.empty("None detected in this window.")
        return

    rows = []
    for alert in alerts.sort_values("ts", ascending=False).head(8).itertuples():
        timestamp = _number(alert.ts)
        time_text = (
            datetime.fromtimestamp(timestamp).astimezone().strftime("%H:%M:%S")
            if timestamp is not None
            else "n/a, waiting for timestamp"
        )
        severity = (
            str(alert.severity).lower()
            if _known_text(alert.severity)
            else ""
        )
        severity_badge = ui.badge(
            ui.esc(severity.upper() if severity else "UNKNOWN"),
            ui.SEVERITY.get(severity, ui.BLUE),
        )
        risk = _number(alert.risk)
        risk_text = f"{int(risk)}/10" if risk is not None else "n/a, waiting for risk score"
        rows.append([
            ui.mono(time_text),
            severity_badge,
            ui.esc(alert.process if _known_text(alert.process) else "unknown application"),
            ui.esc(alert.kind if _known_text(alert.kind) else "n/a, waiting for alert type"),
            ui.esc(alert.message if _known_text(alert.message) else "n/a, waiting for details"),
            ui.mono(risk_text),
        ])
    ui.table(["Time", "Severity", "Application", "Type", "Details", "Risk"], rows)


def _render_overview(range_name, unit):
    """Render Home metrics, charts, alert summaries, and live status."""
    refresh_started = time.perf_counter()
    detailed = st.session_state.get("nw_detail", "Simple") == "Detailed"
    ui.toast_new_high_alert(store)
    seconds = WINDOWS[range_name]
    bucket_seconds = BUCKET_SECONDS[seconds]
    now = time.time()
    start_ts = now - seconds
    previous_start = start_ts - seconds
    local_tz = datetime.now().astimezone().tzinfo

    current = stats.prep(
        store.get_flows_between(start_ts, now),
        tz=local_tz,
    )
    previous = stats.prep(
        store.get_flows_between(previous_start, start_ts),
        tz=local_tz,
    )
    current_alerts, previous_alerts = _alert_windows(
        start_ts, now, previous_start
    )
    capture_state, capture_meta = _capture_state(now)
    traffic = store.get_traffic_series(
        seconds, bucket_seconds, end_ts=now
    )

    ui.insight(stats.insights(
        current,
        prev=previous,
        alerts=current_alerts,
        page="home",
    ))
    ui.how_to_read(
        "This page summarizes real captured flows. Uploads leave this laptop; "
        "downloads arrive here. Tracker and location figures remain unavailable "
        "until destinations are classified or enriched."
    )
    if capture_state == "Running":
        ui.status(True)

    metrics = stats.kpis(current, previous)
    period = f"previous {range_name}"
    current_has_evidence = not current.empty
    previous_has_evidence = not previous.empty
    alerts_current_value = (
        len(current_alerts)
        if current_has_evidence or not current_alerts.empty or capture_state == "Running"
        else None
    )
    alerts_previous_value = (
        len(previous_alerts)
        if previous_has_evidence or not previous_alerts.empty
        else None
    )

    bucketed = _bucket_frame(current, bucket_seconds)
    grouped = bucketed.groupby("_spark_bucket", sort=True)
    if bucketed.empty:
        grouped = None
    data_spark = _sum_spark(grouped, "total") if grouped is not None else []
    up_spark = _sum_spark(grouped, "bytes_up") if grouped is not None else []
    down_spark = _sum_spark(grouped, "bytes_down") if grouped is not None else []
    app_spark = _distinct_spark(grouped, "process") if grouped is not None else []
    destination_spark = _distinct_spark(grouped, "dst_ip") if grouped is not None else []
    alert_spark = _alert_spark(current_alerts, bucket_seconds)

    total = metrics["total"]["value"]
    uploaded = metrics["up"]["value"]
    downloaded = metrics["down"]["value"]
    application_count = metrics["apps"]["value"]
    destination_count = metrics["destinations"]["value"]
    if alerts_current_value == 0:
        alert_note = "None detected in this window."
    elif alerts_current_value == 1:
        alert_note = "1 alert in this window"
    elif alerts_current_value is not None:
        alert_note = f"{alerts_current_value} alerts in this window"
    else:
        alert_note = "n/a, waiting for captured activity"
    cards = [
        {
            "title": "Data moved",
            "value": ui.human(total) if total is not None else None,
            "note": "Combined uploads and downloads.",
            "series": data_spark,
            "color": ui.BLUE,
            "delta": _delta(total, metrics["total"]["previous"], period),
            "help": ui.term("Flow"),
        },
        {
            "title": "Uploaded",
            "value": ui.human(uploaded) if uploaded is not None else None,
            "note": (
                f"{100 * uploaded / total:.0f}% of observed bytes"
                if uploaded is not None and total
                else "n/a, waiting for byte totals"
            ),
            "series": up_spark,
            "color": ui.PURPLE,
            "delta": _delta(uploaded, metrics["up"]["previous"], period),
            "help": ui.term("Upload / Download"),
        },
        {
            "title": "Downloaded",
            "value": ui.human(downloaded) if downloaded is not None else None,
            "note": (
                f"{100 * downloaded / total:.0f}% of observed bytes"
                if downloaded is not None and total
                else "n/a, waiting for byte totals"
            ),
            "series": down_spark,
            "color": ui.BLUE,
            "delta": _delta(downloaded, metrics["down"]["previous"], period),
            "help": ui.term("Upload / Download"),
        },
        {
            "title": "Applications",
            "value": application_count,
            "note": (
                f"{application_count} application"
                f"{' is' if application_count == 1 else 's are'} active"
                if application_count is not None
                else "n/a, waiting for process attribution"
            ),
            "series": app_spark,
            "color": ui.TEAL,
            "delta": _delta(application_count, metrics["apps"]["previous"], period),
            "help": ui.term("Unknown application"),
        },
        {
            "title": "Destinations",
            "value": destination_count,
            "note": (
                f"{destination_count} destination"
                f"{' is' if destination_count == 1 else 's are'} in this window"
                if destination_count is not None
                else "n/a, waiting for destination data"
            ),
            "series": destination_spark,
            "color": ui.AMBER,
            "delta": _delta(
                destination_count, metrics["destinations"]["previous"], period
            ),
            "help": ui.term("Destination"),
        },
        {
            "title": "Alerts",
            "value": alerts_current_value,
            "note": alert_note,
            "series": alert_spark,
            "color": ui.RED,
            "delta": _delta(
                alerts_current_value,
                alerts_previous_value,
                period,
                higher_is_bad=True,
            ),
            "help": ui.term("Flow"),
        },
    ]
    tracker_share = metrics["tracker_share"]["value"]
    if tracker_share is not None:
        tracker_spark = _tracker_spark(grouped) if grouped is not None else []
        cards.append({
            "title": "Tracker share",
            "value": f"{tracker_share * 100:.1f}%",
            "note": "Share of captured bytes sent to classified trackers.",
            "series": tracker_spark,
            "color": ui.RED,
            "delta": _delta(
                tracker_share,
                metrics["tracker_share"]["previous"],
                period,
                higher_is_bad=True,
            ),
            "help": ui.term("Tracker"),
        })
    if detailed:
        ui.kpi_row(cards)
    else:
        ui.kpi_row([cards[0], cards[3], cards[4], cards[5]])

    left, right = st.columns([3, 2])
    with left:
        if traffic.empty:
            with st.container(border=True, key="nwcard_home_volume"):
                ui.question(
                    "What is my laptop sending and receiving right now?",
                    "Lines show combined upload and download rates for each classification.",
                )
                ui.empty("n/a, waiting for traffic buckets.")
        else:
            factor, unit_label = ui.rate_factor(unit)
            volume = traffic.copy()
            volume["time"] = pd.to_datetime(
                volume["bucket"], unit="s", utc=True
            ).dt.tz_convert(local_tz)
            categories = {
                "Normal": "normal_bytes",
                "Tracker": "tracker_bytes",
                "Unclassified": "unclassified_bytes",
            }
            long_frames = []
            for label, column in categories.items():
                series = volume[["time", column]].copy()
                series["traffic_class"] = label
                series["rate"] = (
                    pd.to_numeric(series[column], errors="coerce")
                    / bucket_seconds
                    * factor
                )
                long_frames.append(
                    series[["time", "traffic_class", "rate"]]
                )
            chart_data = pd.concat(long_frames, ignore_index=True)
            traffic_colors = {
                "Normal": ui.CATEGORY_COLOR["Normal"],
                "Tracker": ui.RED,
                "Unclassified": ui.CATEGORY_COLOR["Unclassified"],
            }
            ui.card(
                "What is my laptop sending and receiving right now?",
                px.line(
                    chart_data,
                    x="time",
                    y="rate",
                    color="traffic_class",
                    color_discrete_map=traffic_colors,
                ),
                "home_volume",
                height=320,
                legend=True,
                note=f"{unit_label}, {bucket_seconds}-second buckets",
                how="Uploads and downloads are combined; categories follow host classification.",
            )

    with right:
        hide_bulk = (
            st.toggle(
                "Hide bulk downloads",
                key="home_hide_bulk",
                help=ui.term("Bulk download"),
            )
            if detailed else False
        )
        bulk_mask = current["total"] > BULK_FLOW_BYTES if not current.empty else pd.Series(
            dtype=bool
        )
        bulk_count = int(bulk_mask.sum())
        visible = current.loc[~bulk_mask].copy() if hide_bulk else current.copy()
        if detailed:
            st.caption(
                f"Excluded {bulk_count} flows over 10 MB per 5-second window."
                if hide_bulk
                else f"{bulk_count} flows exceed 10 MB per 5-second window; turn on the toggle to hide them."
            )
        else:
            st.caption("Applications ranked by captured bytes in this time range.")
        if not visible.empty:
            visible["process"] = visible["process"].fillna("unknown")
            app_bytes = (
                visible.groupby("process", dropna=False)["total"]
                .sum()
                .reset_index()
            )
            app_bytes = app_bytes.loc[
                pd.to_numeric(app_bytes["total"], errors="coerce") > 0
            ]
        else:
            app_bytes = pd.DataFrame(columns=["process", "total"])

        if app_bytes.empty:
            with st.container(border=True, key="nwcard_home_apps_empty"):
                ui.question(
                    "Which applications use the most data?",
                    "The donut shows each application's share of visible captured bytes.",
                )
                ui.empty(
                    "No application flows remain after hiding bulk downloads."
                    if hide_bulk and bulk_count
                    else "n/a, waiting for application byte totals."
                )
        else:
            app_bytes = ui.top_other(app_bytes, "process", "total", 6)
            visible_total = float(app_bytes["total"].sum())
            app_bytes["share"] = app_bytes["total"] / visible_total
            app_bytes["size_label"] = app_bytes["total"].map(ui.human)
            app_bytes["plot_label"] = app_bytes["process"].map(ui.esc)
            if detailed:
                fig = px.pie(
                    app_bytes,
                    names="plot_label",
                    values="total",
                    custom_data=["size_label", "share"],
                    hole=0.62,
                )
                fig.update_traces(
                    textinfo="none",
                    hovertemplate=(
                        "%{label}<br>%{customdata[0]}<br>"
                        "%{customdata[1]:.1%} of visible bytes<extra></extra>"
                    ),
                )
                ui.card(
                    "Which applications use the most data?",
                    fig,
                    "home_apps",
                    height=320,
                    legend=True,
                    note="captured bytes and share",
                    how="Hover over a slice to see its readable size and share of visible traffic.",
                )
            ui.table(
                ["Application", "Bytes", "Share"],
                [[
                    ui.esc(row.process),
                    ui.mono(row.size_label),
                    ui.mono(f"{row.share * 100:.1f}%"),
                ] for row in app_bytes.itertuples()],
            )

    if detailed:
        country_col, tracker_col, high_col = st.columns(3)
        with country_col:
            _render_country_card(current)
        with tracker_col:
            _render_tracker_card(current)
        with high_col:
            _render_latest_high_alert(current_alerts)

        with st.container(border=True, key="nwcard_home_alerts"):
            _render_recent_alerts(current_alerts)

    _render_status(
        current,
        previous,
        range_name,
        now,
        capture_state,
        capture_meta,
    )
    refresh_ms = (time.perf_counter() - refresh_started) * 1000
    st.caption(f"Home refresh work: {refresh_ms:.0f} ms")
    ui.footer()


def home_page():
    """Render the Home page and its persistent range and unit controls."""
    ui.setup("Home")

    def render_controls():
        controls, unit = st.columns([3, 1])
        with controls:
            range_name = st.radio(
                "Time range",
                options=list(WINDOWS),
                index=1,
                horizontal=True,
                key="home_range",
            )
        with unit:
            selected_unit = ui.unit_toggle()
        return range_name, selected_unit

    ui.page_header(
        "NetWatch",
        "Live view of what this laptop is talking to. Real captured traffic only.",
        controls=render_controls,
    )
    range_name = st.session_state.get("home_range", "15 min")
    selected_unit = st.session_state.get("nw_unit", ui.UNITS[0])
    st.fragment(_render_overview, run_every=5)(range_name, selected_unit)
