"""Alert feed, evidence details, and application privacy scorecards."""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import stats  # noqa: E402
import store  # noqa: E402
import ui  # noqa: E402


ui.setup("Alerts")
LOCAL_TZ = datetime.now().astimezone().tzinfo
WINDOWS = {
    "5 min": 5 * 60,
    "15 min": 15 * 60,
    "30 min": 30 * 60,
    "1 hour": 60 * 60,
    "6 hours": 6 * 60 * 60,
    "24 hours": 24 * 60 * 60,
}
SEVERITIES = ("high", "warn", "info")
SEVERITY_LABELS = {"high": "High", "warn": "Warning", "info": "Info"}
SEVERITY_COLORS = {
    "high": ui.RED,
    "warn": ui.AMBER,
    "info": ui.BLUE,
}
ALERT_LIMIT = 10000
_MISSING = {"", "??", "n/a", "na", "nan", "none", "null", "<na>"}


def _known(value):
    """Return whether a stored value contains useful text."""
    return value is not None and not pd.isna(value) and str(value).strip().lower() not in _MISSING


def _number(value):
    """Return a finite numeric value or None."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if pd.notna(number) and number not in (float("inf"), float("-inf")) else None


def _boolean(value):
    if isinstance(value, bool):
        return value
    number = _number(value)
    if number in (0, 1):
        return bool(number)
    return None


def _severity(value):
    if not _known(value):
        return "info"
    text = str(value).strip().lower()
    return {"critical": "high", "medium": "warn", "warning": "warn"}.get(text, text)


def _evidence(value):
    """Parse saved JSON, preserving malformed legacy content for an explicit message."""
    if not _known(value):
        return None, None
    if isinstance(value, (dict, list)):
        return value, None
    try:
        return json.loads(str(value)), None
    except json.JSONDecodeError:
        return None, "Evidence is present but is not valid JSON."


def _risk_score(row):
    """Use a stored score, or derive the base score for legacy NULL-risk alerts."""
    risk = _number(row.get("risk"))
    if risk is None or risk != int(risk) or not 1 <= risk <= 10:
        return stats.risk_score(row.get("severity"))
    return int(risk)


def _prepare_alerts(alerts):
    """Normalize legacy alert rows and create timestamps and risk scores for display."""
    frame = alerts.copy() if isinstance(alerts, pd.DataFrame) else pd.DataFrame()
    for column in (
        "id", "ts", "first_seen", "last_seen", "risk", "count",
        "severity", "process", "kind", "message", "destination", "domain",
        "evidence",
    ):
        if column not in frame:
            frame[column] = pd.NA
    frame["severity"] = frame["severity"].map(_severity)
    frame["_first_seen"] = pd.to_numeric(frame["first_seen"], errors="coerce").fillna(
        pd.to_numeric(frame["ts"], errors="coerce")
    )
    frame["_last_seen"] = pd.to_numeric(frame["last_seen"], errors="coerce").fillna(
        pd.to_numeric(frame["ts"], errors="coerce")
    )
    frame["_count"] = (
        pd.to_numeric(frame["count"], errors="coerce")
        .fillna(1)
        .clip(lower=1)
        .astype(int)
    )
    frame["_risk"] = [
        _risk_score(row)
        for row in frame.to_dict("records")
    ]
    frame["_last_seen_time"] = pd.to_datetime(
        frame["_last_seen"], unit="s", utc=True, errors="coerce"
    ).dt.tz_convert(LOCAL_TZ)
    return frame


def _delta(current, previous, period, higher_is_bad=True):
    if current is None or previous is None:
        return '<div class="nw-delta">n/a, waiting for prior-period data</div>'
    return ui.delta(current, previous, period, higher_is_bad=higher_is_bad)


def _filter_pills(label, options, key):
    """Render a multi-select chip group, retaining valid selections as options change."""
    options = list(options)
    options_key = key + "_choices"
    previous_options = st.session_state.get(options_key)
    selected = st.session_state.get(key)
    if selected is None or previous_options is None:
        selected = options
    elif selected == previous_options:
        selected = options
    else:
        selected = [value for value in selected if value in options]

    if not options:
        st.session_state[key] = []
        st.session_state[options_key] = []
        st.caption(f"{label}: none available in this window")
        return []

    st.session_state[key] = selected
    st.session_state[options_key] = options
    if hasattr(st, "pills"):
        values = st.pills(
            label,
            options,
            selection_mode="multi",
            key=key,
        )
    else:
        values = st.multiselect(label, options, key=key)
    return list(values or [])


def _apply_filters(alerts, severities, kinds, applications, search):
    filtered = alerts.copy()
    filtered = filtered.loc[filtered["severity"].isin(severities)]
    if kinds:
        filtered = filtered.loc[filtered["kind"].fillna("").astype(str).isin(kinds)]
    if applications:
        filtered = filtered.loc[
            filtered["process"].fillna("").astype(str).isin(applications)
        ]
    if search:
        columns = [
            column for column in ("process", "message", "destination", "domain")
            if column in filtered
        ]
        if columns:
            searchable = (
                filtered[columns]
                .fillna("")
                .astype(str)
                .agg(" ".join, axis=1)
                .str.casefold()
            )
            filtered = filtered.loc[searchable.str.contains(search.casefold(), regex=False)]
    return filtered.sort_values("_last_seen", ascending=False)


def _kpis(current, previous, period):
    def counts(frame):
        severity_counts = frame["severity"].value_counts()
        return {
            "total": len(frame),
            "high": int(severity_counts.get("high", 0)),
            "warn": int(severity_counts.get("warn", 0)),
            "info": int(severity_counts.get("info", 0)),
            "apps": int(frame["process"].fillna("unknown").astype(str).nunique()),
            "risk": float(frame["_risk"].mean()) if not frame.empty else None,
        }

    current_values = counts(current)
    previous_values = counts(previous)
    notes = {
        "total": "None detected in this window." if current_values["total"] == 0 else "Recorded alert events.",
        "high": "No high-severity alerts." if current_values["high"] == 0 else "Needs attention.",
        "warn": "No warnings." if current_values["warn"] == 0 else "Worth a look.",
        "info": "No information alerts." if current_values["info"] == 0 else "For awareness.",
        "apps": "No applications flagged." if current_values["apps"] == 0 else "Applications with alerts.",
        "risk": "n/a, waiting for recorded alerts" if current_values["risk"] is None else "Average recorded score.",
    }
    definitions = [
        ("Total alerts", "total", ui.BLUE),
        ("High", "high", ui.RED),
        ("Warning", "warn", ui.AMBER),
        ("Info", "info", ui.BLUE),
        ("Applications flagged", "apps", ui.PURPLE),
        ("Average risk", "risk", ui.RED),
    ]
    cards = []
    for title, key, color in definitions:
        value = current_values[key]
        previous_value = previous_values[key]
        if key == "risk":
            value = f"{value:.1f}/10" if value is not None else None
            previous_value = previous_value
        cards.append({
            "title": title,
            "value": value,
            "note": notes[key],
            "color": color,
            "delta": _delta(
                current_values[key],
                previous_value,
                period,
                higher_is_bad=True,
            ),
            "help": ui.term("Flow"),
        })
    ui.kpi_row(cards)


def _overall_privacy(flows):
    """Show the shared all-traffic privacy score and its component deductions."""
    with st.container(border=True, key="nwcard_alerts_overall_privacy"):
        ui.question(
            "How private is the observed traffic overall?",
            "The 0-100 score falls with known tracker traffic, HTTP, broad country reach, and unknown applications.",
        )
        result = stats.privacy_score(flows)
        if result is None:
            message = (
                "n/a, waiting for captured flows"
                if flows.empty
                else "n/a, waiting for complete tracker classification and destination locations"
            )
            ui.empty(message)
            return

        score = result["score"]
        grade = result["grade"]
        color = ui.GRADE.get(grade, ui.AMBER)
        left, right = st.columns([1, 3])
        with left:
            st.markdown(
                f"<div style='font-size:1.55rem;font-weight:700'>"
                f"{ui.esc('{:.1f}/100'.format(score))} "
                f"{ui.badge(ui.esc(grade), color)}</div>",
                unsafe_allow_html=True,
            )
        with right:
            st.markdown(ui.bar(score, color, wide=True), unsafe_allow_html=True)
            st.caption(
                "Tracker {0:.1f}% · HTTP {1:.1f}% · "
                "{2} known countries · Unattributed {3:.1f}%".format(
                    result["parts"]["tracker_share"] * 100,
                    result["parts"]["unencrypted_share"] * 100,
                    result["parts"]["countries"],
                    result["parts"]["unattributed_share"] * 100,
                )
            )


def _render_alert_row(row, selected_id):
    alert_id = int(row["id"])
    severity = row["severity"]
    risk = int(row["_risk"])
    process = row.get("process")
    kind = row.get("kind")
    message = row.get("message")
    message = str(message) if _known(message) else "n/a, waiting for alert details"
    if len(message) > 105:
        message = message[:102] + "..."
    count_text = "x{}".format(int(row["_count"]))
    last_seen = _format_timestamp(row["_last_seen"])

    with st.container(border=True, key=f"nw_alert_row_{alert_id}"):
        columns = st.columns([0.55, 1.15, 0.8, 1.2, 1.25, 3.2, 0.55, 1.5])
        columns[0].markdown(ui.risk_circle(risk), unsafe_allow_html=True)
        if columns[1].button(
            f"NW-{alert_id:04d}",
            key=f"al_select_{alert_id}",
            type="primary" if selected_id == alert_id else "secondary",
            use_container_width=True,
        ):
            st.session_state["al_detail_id"] = alert_id
            selected_id = alert_id
        color = SEVERITY_COLORS.get(severity, ui.BLUE)
        columns[2].markdown(
            ui.badge(ui.esc(severity.upper()), color),
            unsafe_allow_html=True,
        )
        columns[3].markdown(
            ui.esc(process if _known(process) else "unknown application")
        )
        columns[4].markdown(
            ui.esc(kind if _known(kind) else "n/a, waiting for alert type")
        )
        columns[5].markdown(ui.esc(message))
        columns[6].markdown(ui.mono(count_text), unsafe_allow_html=True)
        columns[7].markdown(ui.mono(last_seen), unsafe_allow_html=True)
    return selected_id


def _host_for_ip(hosts, ip):
    if not ip or hosts.empty or "ip" not in hosts:
        return {}
    matches = hosts.loc[hosts["ip"].fillna("").astype(str) == str(ip)]
    return matches.iloc[0].to_dict() if not matches.empty else {}


def _evidence_rows(raw):
    parsed, error = _evidence(raw)
    if error:
        return [["Evidence", ui.esc(error)]]
    if parsed is None:
        return [["Evidence", ui.esc("n/a, waiting for recorded evidence")]]

    rows = []

    def add_values(prefix, value):
        if isinstance(value, dict):
            for key, child in sorted(value.items(), key=lambda item: str(item[0])):
                add_values(
                    "{}.{}".format(prefix, key) if prefix else str(key),
                    child,
                )
        elif isinstance(value, list):
            rows.append([
                ui.esc(prefix or "Evidence"),
                ui.esc(json.dumps(value, ensure_ascii=False)),
            ])
        else:
            rendered = json.dumps(value, ensure_ascii=False)
            rows.append([ui.esc(prefix or "Evidence"), ui.esc(rendered)])

    add_values("", parsed)
    return rows or [["Evidence", ui.esc("n/a, no evidence values recorded")]]


def _risk_breakdown(row, host):
    severity = row.get("severity")
    base = stats.risk_score(severity)
    risk_value = _number(row.get("risk"))
    parsed, _ = _evidence(row.get("evidence"))
    evidence = parsed if isinstance(parsed, dict) else {}
    factors = evidence.get("risk_factors")
    kind = str(row.get("kind") or "").casefold()

    if risk_value is None:
        return [
            ["Base ({})".format(severity), "+{}".format(base)],
            ["Known tracker", "n/a, legacy factors not recorded"],
            ["Upload ratio >5x", "n/a, legacy factors not recorded"],
            ["Idle", "n/a, legacy factors not recorded"],
            ["Score source", "Derived from severity; stored risk was NULL"],
        ]

    if isinstance(factors, dict):
        tracker = _boolean(factors.get("is_tracker"))
        if "is_tracker" not in factors and _known(host.get("is_tracker")):
            tracker = _boolean(host["is_tracker"])
        ratio = _number(factors.get("upload_ratio"))
        idle = _boolean(factors.get("idle"))
    else:
        tracker = _boolean(evidence.get("is_tracker"))
        if tracker is None and "tracker" in kind:
            tracker = True
        if tracker is None and _known(host.get("is_tracker")):
            tracker = _boolean(host["is_tracker"])
        ratio = _number(evidence.get("upload_ratio"))
        spike = ratio > 5 if ratio is not None else (
            True if "upload spike" in kind else None
        )
        idle = True if "idle transfer" in kind else None
        if idle is None and _number(evidence.get("idle_seconds")) is not None:
            idle = True
    if isinstance(factors, dict):
        spike = ratio > 5 if ratio is not None else None

    tracker_bonus = (
        "+1" if tracker is True else "+0" if tracker is False else "n/a, not recorded"
    )
    spike_bonus = (
        "+1" if spike is True
        else "+0" if spike is False
        else "n/a, not recorded"
    )
    idle_bonus = (
        "+1" if idle is True else "+0" if idle is False else "n/a, not recorded"
    )
    return [
        ["Base ({})".format(severity), "+{}".format(base)],
        ["Known tracker", tracker_bonus],
        ["Upload ratio >5x", spike_bonus],
        ["Idle", idle_bonus],
    ]


def _render_detail(selected_id, alerts, hosts):
    with st.container(border=True, key="nwcard_alert_detail"):
        ui.question(
            "What evidence supports this alert?",
            "Risk is an evidence score, not proof of malicious activity or a blocked connection.",
        )
        if selected_id is None or selected_id not in set(alerts["id"].astype(int)):
            ui.empty("Select an alert to see its details")
            return

        fresh = store.get_alert(int(selected_id))
        record = fresh.iloc[0].to_dict() if not fresh.empty else {}
        if not record:
            selected = alerts.loc[alerts["id"].astype(int) == int(selected_id)]
            record = selected.iloc[0].to_dict() if not selected.empty else {}
        if not record:
            ui.empty("n/a, the selected alert is no longer available")
            return

        row = _prepare_alerts(pd.DataFrame([record])).iloc[0].to_dict()
        destination = row.get("destination")
        destination = str(destination) if _known(destination) else None
        host = _host_for_ip(hosts, destination)
        domain = row.get("domain")
        if not _known(domain):
            domain = host.get("domain")
        category = host.get("category")
        if not _known(category):
            host_tracker = _number(host.get("is_tracker"))
            category = (
                "Normal" if host_tracker == 0
                else "Unclassified" if host_tracker is None
                else "n/a, waiting for tracker category"
            )
        risk = _risk_score(row)
        severity = row["severity"]
        color = SEVERITY_COLORS.get(severity, ui.BLUE)
        top = st.columns([1.2, 1, 1])
        top[0].markdown(
            f"**NW-{int(row['id']):04d}**",
        )
        top[1].markdown(
            ui.badge(ui.esc(severity.upper()), color),
            unsafe_allow_html=True,
        )
        top[2].markdown(ui.risk_circle(risk), unsafe_allow_html=True)

        detail_rows = [
            ["Risk breakdown", ""],
        ]
        detail_rows.extend(_risk_breakdown(row, host))
        detail_rows.extend([
            ["Risk score", ui.mono("{}/10".format(risk))],
            ["First seen", ui.mono(_format_timestamp(row.get("_first_seen")))],
            ["Last seen", ui.mono(_format_timestamp(row.get("_last_seen")))],
            ["Count", ui.mono("x{}".format(int(row.get("_count", 1))))],
            ["Application", row.get("process") if _known(row.get("process")) else "n/a, not recorded"],
            ["Destination IP", ui.mono(destination) if destination else "n/a, not recorded"],
            ["Domain", domain if _known(domain) else "n/a, waiting for DNS/enrichment"],
            ["Country", host.get("country") if _known(host.get("country")) else "n/a, waiting for enrichment"],
            ["ISP", host.get("isp") if _known(host.get("isp")) else "n/a, waiting for enrichment"],
            ["Category", category],
        ])
        ui.table(
            ["Field", "Recorded value"],
            [[ui.esc(label), value if "<span class=\"nw-mono\">" in value else ui.esc(value)]
             for label, value in detail_rows],
        )

        st.markdown("**Recorded evidence**")
        ui.table(["Evidence item", "Value"], _evidence_rows(row.get("evidence")))


def _render_charts(alerts):
    left, right = st.columns(2)
    with left:
        if alerts.empty:
            with st.container(border=True, key="nwcard_alert_severity_empty"):
                ui.question(
                    "What severity were the alerts?",
                    "The chart follows the current time range and filters.",
                )
                ui.empty("None detected in this window.")
        else:
            counts = (
                alerts["severity"]
                .value_counts()
                .reindex(SEVERITIES, fill_value=0)
                .rename_axis("severity")
                .reset_index(name="alerts")
            )
            counts["label"] = counts["severity"].map(SEVERITY_LABELS)
            ui.card(
                "What severity were the alerts?",
                px.pie(
                    counts,
                    names="label",
                    values="alerts",
                    hole=0.58,
                    color="severity",
                    color_discrete_map=SEVERITY_COLORS,
                ),
                "alert_severity",
                height=300,
                legend=True,
                note="alerts in this window",
                how="High is red, warning is amber, and information is blue.",
            )

    with right:
        if alerts.empty:
            with st.container(border=True, key="nwcard_alert_timeline_empty"):
                ui.question(
                    "When were the alerts last seen?",
                    "Each point counts recorded alert rows in a five-minute bucket.",
                )
                ui.empty("n/a, waiting for alert history.")
        else:
            timeline = (
                alerts.dropna(subset=["_last_seen_time"])
                .groupby(pd.Grouper(key="_last_seen_time", freq="5min"))
                .size()
                .rename("alerts")
                .reset_index()
            )
            if timeline.empty:
                with st.container(border=True, key="nwcard_alert_timeline_unknown"):
                    ui.question(
                        "When were the alerts last seen?",
                        "Each point counts recorded alert rows in a five-minute bucket.",
                    )
                    ui.empty("n/a, waiting for alert timestamps.")
            else:
                ui.card(
                    "When were the alerts last seen?",
                    px.line(
                        timeline,
                        x="_last_seen_time",
                        y="alerts",
                        markers=True,
                    ),
                    "alert_timeline",
                    height=300,
                    note="alerts per 5 minutes",
                    how="A point counts alerts by last-seen time, including repeated events.",
                )


def _largest_deduction(parts):
    if not isinstance(parts, dict):
        return "n/a, waiting for complete privacy evidence"
    deductions = [
        ("Known trackers", _number(parts.get("tracker_penalty"))),
        ("Unencrypted HTTP", _number(parts.get("unencrypted_penalty"))),
        ("Countries beyond three", _number(parts.get("country_penalty"))),
        ("Unattributed traffic", _number(parts.get("unattributed_penalty"))),
    ]
    measured = [(name, amount) for name, amount in deductions if amount is not None]
    if not measured:
        return "n/a, waiting for privacy evidence"
    name, amount = max(measured, key=lambda item: item[1])
    return "No measured deduction" if amount <= 0 else "{} ({:.1f} pts)".format(name, amount)


def _render_app_privacy(flows):
    with st.container(border=True, key="nwcard_app_privacy"):
        ui.question(
            "Which applications have the lowest privacy scores?",
            "Scores cover apps with at least 10 KB; unclassified bytes are excluded from tracker share.",
        )
        if flows.empty:
            ui.empty("n/a, waiting for captured flows in this window.")
            st.caption("n/a, waiting to count unclassified flow records.")
            return

        scorecard = stats.app_privacy(flows)
        positive = pd.to_numeric(flows["total"], errors="coerce") > 0
        unclassified = flows["is_tracker"].isna() & positive
        excluded_count = int(unclassified.sum())
        st.caption(
            "{} unclassified flow records excluded from tracker-share calculation.".format(
                excluded_count
            )
        )
        if scorecard.empty:
            ui.empty("n/a, waiting for applications with at least 10 KB of traffic.")
            return

        app_keys = flows["process"].fillna("unknown").astype(str)
        rows = []
        for app in scorecard.itertuples():
            parts = app.parts if isinstance(app.parts, dict) else None
            app_flows = flows.loc[app_keys == str(app.process)]
            app_unclassified = int(
                (app_flows["is_tracker"].isna() & (app_flows["total"] > 0)).sum()
            )
            tracker_share = (
                _number(parts.get("tracker_share")) if parts else None
            )
            encrypted = stats.encrypted_share(app_flows)
            countries = parts.get("countries") if parts else None
            if _number(app.score) is None:
                score_cell = ui.esc("n/a, waiting for classification and location")
                grade_cell = ui.esc("n/a")
                tracker_text = ui.esc("n/a, waiting for classification")
                why_text = ui.esc(_largest_deduction(parts))
            else:
                score = float(app.score)
                grade = str(app.grade)
                color = ui.GRADE.get(grade, ui.AMBER)
                score_cell = (
                    f"{ui.badge(ui.esc(grade), color)} "
                    f"{ui.esc('{:.1f}/100'.format(score))}<br>"
                    f"{ui.bar(score, color, wide=True)}"
                )
                grade_cell = ui.badge(ui.esc(grade), color)
                tracker_text = (
                    ui.esc("{:.1f}%".format(tracker_share * 100))
                    if tracker_share is not None
                    else ui.esc("n/a, waiting for classification")
                )
                why_text = ui.esc(_largest_deduction(parts))

            encrypted_text = (
                ui.esc("{:.1f}%".format(encrypted * 100))
                if encrypted is not None
                else ui.esc("n/a, waiting for port data")
            )
            rows.append([
                ui.esc(app.process),
                grade_cell,
                score_cell,
                tracker_text,
                encrypted_text,
                ui.esc(
                    str(int(app.destinations))
                    if _number(app.destinations) is not None
                    else "n/a, waiting for destination data"
                ),
                ui.esc(
                    str(int(countries))
                    if _number(countries) is not None
                    else "n/a, waiting for locations"
                ),
                why_text,
                ui.esc(str(app_unclassified)),
            ])

        ui.table(
            [
                "Application", "Grade", "Privacy score", "Tracker share",
                "Encrypted", "Destinations", "Countries", "Why", "Unclassified flows",
            ],
            rows,
        )


def _format_timestamp(value):
    timestamp = _number(value)
    if timestamp is None:
        return "n/a, waiting for alert history"
    return datetime.fromtimestamp(timestamp, LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S")


def alerts_view():
    """Render filtered alert evidence, severity trends, and privacy scores."""
    detailed = st.session_state.get("nw_detail", "Simple") == "Detailed"
    ui.toast_new_high_alert(store)
    now = time.time()
    range_name = st.session_state.get("al_window", "15 min")
    if range_name not in WINDOWS:
        range_name = "15 min"
    seconds = WINDOWS[range_name]
    period = "previous {}".format(range_name)
    all_alerts = _prepare_alerts(store.get_alerts(limit=ALERT_LIMIT))
    flows = stats.prep(store.get_flows(since_seconds=seconds), tz=LOCAL_TZ)
    hosts = store.get_hosts()

    cutoff = now - seconds
    previous_cutoff = cutoff - seconds
    if all_alerts.empty:
        current_alerts = all_alerts.copy()
        previous_alerts = all_alerts.copy()
    else:
        current_alerts = all_alerts.loc[all_alerts["_last_seen"] >= cutoff].copy()
        previous_alerts = all_alerts.loc[
            (all_alerts["_last_seen"] >= previous_cutoff)
            & (all_alerts["_last_seen"] < cutoff)
        ].copy()

    ui.insight(
        stats.insights(
            flows,
            alerts=current_alerts,
            page="alerts",
        )
    )
    ui.how_to_read(
        "Alert risk is a 1-10 evidence score, not proof of malicious activity. "
        "Repeated alerts update their count and last-seen time. Privacy scores "
        "remain unavailable until the required traffic and enrichment evidence exists."
    )
    if detailed:
        privacy_columns = st.columns([2, 3])
        with privacy_columns[0]:
            _overall_privacy(flows)
        with privacy_columns[1]:
            _kpis(current_alerts, previous_alerts, period)
    else:
        _kpis(current_alerts, previous_alerts, period)

    filter_columns = st.columns([1, 2, 3, 2])
    with filter_columns[0]:
        selected_severity = _filter_pills(
            "Severity",
            list(SEVERITIES),
            "al_severity_chips",
        )
    kinds = sorted(
        current_alerts["kind"].dropna().astype(str).unique()
    ) if not current_alerts.empty else []
    applications = sorted(
        current_alerts["process"].dropna().astype(str).unique()
    ) if not current_alerts.empty else []
    with filter_columns[1]:
        selected_kinds = _filter_pills("Alert kind", kinds, "al_kind_chips")
    with filter_columns[2]:
        selected_apps = _filter_pills(
            "Application",
            applications,
            "al_application_chips",
        )
    with filter_columns[3]:
        search = st.text_input(
            "Search process, message, destination, or domain",
            key="al_search",
            placeholder="Search alerts",
        )
    filtered = _apply_filters(
        current_alerts,
        selected_severity,
        selected_kinds,
        selected_apps,
        search,
    )

    selected_id = st.session_state.get("al_detail_id")
    if selected_id is not None and (
        filtered.empty or int(selected_id) not in set(filtered["id"].astype(int))
    ):
        selected_id = None

    table_col, detail_col = st.columns([1.65, 1])
    with table_col:
        ui.question(
            "Which alerts need attention?",
            "Select an alert ID to open its recorded evidence.",
        )
        if filtered.empty:
            if current_alerts.empty:
                ui.empty("None detected in this window.")
                st.markdown(
                    "Rules checked every 5 seconds: upload spike, large upload, "
                    "idle transfer (Windows), tracker upload, first tracker contact, "
                    "and new public destination."
                )
            else:
                ui.empty("No alerts match these filters in this window.")
        else:
            headers = st.columns([0.55, 1.15, 0.8, 1.2, 1.25, 3.2, 0.55, 1.5])
            for column, heading in zip(
                headers,
                ("Risk", "Alert ID", "Severity", "Application", "Type", "Description", "Count", "Last seen"),
            ):
                column.markdown(f"**{ui.esc(heading)}**")
            for _, row in filtered.head(50).iterrows():
                selected_id = _render_alert_row(row, selected_id)

    with detail_col:
        _render_detail(selected_id, filtered, hosts)

    if detailed:
        _render_charts(filtered)
        _render_app_privacy(flows)
    ui.footer()


def _header_controls():
    """Render the Alerts time window in the page-header control row."""
    range_name = st.session_state.get("al_window", "15 min")
    if range_name not in WINDOWS:
        range_name = "15 min"
    st.radio(
        "Time range",
        options=list(WINDOWS),
        index=list(WINDOWS).index(range_name),
        horizontal=True,
        key="al_window",
    )


ui.page_header(
    "Alerts and Privacy",
    "Evidence-based alerts and application privacy scores from recorded traffic.",
    controls=_header_controls,
)
st.fragment(alerts_view, run_every=5)()
