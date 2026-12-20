"""Traffic, protocol, destination risk and time-of-day analytics."""
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import enrich  # noqa: E402
import report_pdf  # noqa: E402
import stats  # noqa: E402
import store  # noqa: E402
import ui  # noqa: E402

ui.setup("Analytics")

LOCAL_TZ = datetime.now().astimezone().tzinfo
WINDOWS = {
    "5 min": 300,
    "15 min": 900,
    "30 min": 1800,
    "1 hour": 3600,
    "6 hours": 21600,
    "24 hours": 86400,
}

with st.sidebar:
    live = st.toggle("Live refresh", value=True, key="an_live")


def _readable_share(value, waiting):
    """Formats a measured 0-1 share without turning missing data into zero."""
    return f"{100 * value:.1f}%" if value is not None else f"n/a, {waiting}"


def _readable_size(value):
    """Formats bytes without interpreting unavailable values as zero."""
    return ui.size(value) if value is not None else "n/a, waiting for byte totals"


def _byte_axis(fig, values, axis="y"):
    """Replaces raw byte ticks with values formatted by the shared UI helper."""
    numbers = pd.to_numeric(pd.Series(values), errors="coerce").dropna()
    if numbers.empty:
        return fig
    maximum = float(numbers.max())
    if maximum <= 0:
        return fig
    ticks = [maximum * step / 4 for step in range(5)]
    labels = [ui.size(value) for value in ticks]
    if axis == "x":
        fig.update_xaxes(tickmode="array", tickvals=ticks, ticktext=labels)
    else:
        fig.update_yaxes(tickmode="array", tickvals=ticks, ticktext=labels)
    return fig


def _app_encrypted_share(df, process):
    """Returns port-443 share for one application's observed flows."""
    if df.empty or "process" not in df:
        return None
    app_flows = df[df["process"].fillna("unknown").astype(str) == str(process)]
    return stats.encrypted_share(app_flows)


def _delta(current, previous, period, higher_is_bad=None, waiting="n/a, waiting for prior data"):
    """Formats a period change only when both periods have observed values."""
    if current is None or previous is None:
        return f'<div class="nw-delta">{ui.esc(waiting)}</div>'
    return ui.delta(current, previous, period, higher_is_bad=higher_is_bad)


@st.cache_data(show_spinner=False, ttl=300)
def _cached_pdf(window_name, report_data):
    """Build and cache a PDF for the selected window and its exact data snapshot."""
    return report_pdf.build_pdf(report_data)


def analytics_view():
    """Render analytics from the selected live window and retained real history."""
    detailed = st.session_state.get("nw_detail", "Simple") == "Detailed"
    ui.toast_new_high_alert(store)
    if not detailed:
        st.markdown(
            """<style>
            .st-key-nwcard_an_mix, .st-key-nwcard_an_mix_empty,
            .st-key-nwcard_an_alerts_empty, .st-key-nwcard_an_alert_polar,
            .st-key-nwcard_an_risk, .st-key-nwcard_an_updown_empty,
            .st-key-nwcard_an_updown, .st-key-nwcard_an_ratio_empty,
            .st-key-nwcard_an_upload_ratio, .st-key-nwcard_an_encryption_empty,
            .st-key-nwcard_an_encryption, .st-key-nwcard_an_domestic_empty,
            .st-key-nwcard_an_domestic_unknown, .st-key-nwcard_an_domestic,
            .st-key-nwcard_an_tracker_empty, .st-key-nwcard_an_tracker,
            .st-key-nwcard_an_newdest, .st-key-nwcard_an_hourly,
            .st-key-nwcard_an_privacy_empty, .st-key-nwcard_an_app_privacy,
            .st-key_an_privacy {display:none !important;}
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_proto) > :is([data-testid="stColumn"], [data-testid="column"]):first-child,
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_proto_empty) > :is([data-testid="stColumn"], [data-testid="column"]):first-child,
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_volume) > :is([data-testid="stColumn"], [data-testid="column"]):first-child,
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_volume_empty) > :is([data-testid="stColumn"], [data-testid="column"]):first-child,
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_rank) > :is([data-testid="stColumn"], [data-testid="column"]):nth-child(2),
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_rank_empty) > :is([data-testid="stColumn"], [data-testid="column"]):nth-child(2) {
              flex:1 1 100% !important;}
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_proto) > :is([data-testid="stColumn"], [data-testid="column"]):nth-child(2),
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_proto_empty) > :is([data-testid="stColumn"], [data-testid="column"]):nth-child(2),
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_volume) > :is([data-testid="stColumn"], [data-testid="column"]):nth-child(2),
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_volume_empty) > :is([data-testid="stColumn"], [data-testid="column"]):nth-child(2),
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_rank) > :is([data-testid="stColumn"], [data-testid="column"]):first-child,
            div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_an_rank_empty) > :is([data-testid="stColumn"], [data-testid="column"]):first-child {
              display:none !important;}
            </style>""",
            unsafe_allow_html=True,
        )
    window_name = st.session_state.get("an_window", "15 min")
    seconds = WINDOWS[window_name]
    now = time.time()
    cutoff = now - seconds

    df = stats.prep(store.get_flows(since_seconds=seconds), tz=LOCAL_TZ)
    previous_flows = stats.prep(
        store.get_flows_between(cutoff - seconds, cutoff), tz=LOCAL_TZ
    )
    alerts = store.get_alerts(limit=10000)
    if not alerts.empty:
        alert_times = pd.to_numeric(
            alerts.get("last_seen", alerts.get("ts")), errors="coerce"
        )
        alerts = alerts.loc[alert_times >= cutoff].copy()
        alerts["severity"] = alerts["severity"].astype(str).str.lower().replace(
            {"critical": "high", "medium": "warn"}
        )
        alerts["count"] = pd.to_numeric(
            alerts.get("count", pd.Series(1, index=alerts.index)),
            errors="coerce",
        ).fillna(1)

    metrics = stats.kpis(df, previous_flows)
    period = f"previous {window_name}"
    home_country = enrich.home_country()
    privacy = stats.privacy_score(df)
    app_privacy = stats.app_privacy(df)
    risk = stats.destination_risk(df, alerts).head(10)
    new_destinations = stats.new_destinations(since_seconds=3600)
    recent_flow_history = store.get_flows(since_seconds=3600)
    new_destination_count = len(new_destinations) if not recent_flow_history.empty else None
    insights = stats.insights(df, prev=previous_flows, alerts=alerts, page="analytics")

    ui.status(not df.empty and time.time() - df["window_start"].max() < 20)
    ui.insight(insights)
    ui.how_to_read(
        "Charts summarize captured flow bytes in the selected window. Port 443 is treated "
        "as encrypted and port 80 as unencrypted HTTP; payload contents are not inspected. "
        "Location is approximate, and destination risk is an evidence score, not a verdict."
    )

    dns_count, unique_domains = stats.dns_summary(seconds)
    dns_history = store.get_dns_queries(since_seconds=seconds * 2)
    if not dns_history.empty:
        dns_history["ts"] = pd.to_numeric(dns_history["ts"], errors="coerce")
        previous_dns = dns_history[
            (dns_history["ts"] >= cutoff - seconds)
            & (dns_history["ts"] < cutoff)
        ]
        previous_dns_count = len(previous_dns) if not previous_dns.empty else None
        previous_unique_domains = (
            int(previous_dns["domain"].nunique())
            if not previous_dns.empty else None
        )
    else:
        previous_dns_count = None
        previous_unique_domains = None
    encrypted = stats.encrypted_share(df)
    unencrypted = stats.unencrypted_share(df)
    attribution = stats.attribution_coverage(df)
    tracker_share = metrics["tracker_share"]["value"]
    peak_rate = metrics["peak_rate"]["value"]

    kpi_items = [
        dict(
            title="Data moved",
            value=_readable_size(metrics["total"]["value"])
            if metrics["total"]["value"] is not None else None,
            color=ui.BLUE,
            note="uploaded and downloaded",
            delta=_delta(metrics["total"]["value"], metrics["total"]["previous"], period),
            help="Combined uploaded and downloaded bytes.",
        ),
        dict(
            title="Uploaded",
            value=_readable_size(metrics["up"]["value"])
            if metrics["up"]["value"] is not None else None,
            color=ui.PURPLE,
            note="sent from this laptop",
            delta=_delta(metrics["up"]["value"], metrics["up"]["previous"], period),
            help="Bytes sent from this laptop.",
        ),
        dict(
            title="Downloaded",
            value=_readable_size(metrics["down"]["value"])
            if metrics["down"]["value"] is not None else None,
            color=ui.BLUE,
            note="received by this laptop",
            delta=_delta(metrics["down"]["value"], metrics["down"]["previous"], period),
            help="Bytes received by this laptop.",
        ),
        dict(
            title="Destinations",
            value=metrics["destinations"]["value"],
            color=ui.TEAL,
            note="unique observed destination IPs",
            delta=_delta(
                metrics["destinations"]["value"], metrics["destinations"]["previous"], period
            ),
            help="Unique destination IP addresses in the selected window.",
        ),
        dict(
            title="Tracker traffic",
            value=_readable_share(tracker_share, "destination classification"),
            color=ui.RED,
            note="share of observed bytes",
            delta=_delta(
                tracker_share, metrics["tracker_share"]["previous"], period,
                higher_is_bad=True, waiting="n/a, waiting for classification",
            ),
            help="Bytes sent to classified tracker destinations divided by all observed bytes.",
        ),
        dict(
            title="Encrypted / HTTP",
            value=(
                f"{_readable_share(encrypted, 'port data')} / "
                f"{_readable_share(unencrypted, 'port data')}"
            ),
            color=ui.BLUE,
            note="port 443 / port 80",
            delta=_delta(
                encrypted, stats.encrypted_share(previous_flows), period,
                higher_is_bad=False, waiting="n/a, waiting for port history",
            ),
            help="Port 443 share is treated as encrypted; port 80 share is unencrypted HTTP.",
        ),
        dict(
            title="Peak rate",
            value=ui.rate(peak_rate) if peak_rate is not None else None,
            color=ui.PURPLE,
            note="highest observed 5-second window",
            delta=_delta(
                peak_rate, metrics["peak_rate"]["previous"], period,
                waiting="n/a, waiting for rate history",
            ),
            help="Highest bytes-per-second average in any observed five-second flow window.",
        ),
        dict(
            title="DNS queries",
            value=dns_count,
            color=ui.TEAL,
            note="observed in the selected window",
            delta=_delta(
                dns_count, previous_dns_count,
                period,
                waiting="n/a, waiting for DNS history",
            ),
            help="DNS queries observed in the selected window.",
        ),
        dict(
            title="Unique domains",
            value=unique_domains,
            color=ui.BLUE,
            note="queried names in the selected window",
            delta=_delta(
                unique_domains, previous_unique_domains,
                period,
                waiting="n/a, waiting for DNS history",
            ),
            help="Unique DNS query names observed in the selected window.",
        ),
        dict(
            title="Attribution coverage",
            value=_readable_share(attribution / 100 if attribution is not None else None,
                                  "process attribution"),
            color=ui.AMBER,
            note="bytes matched to a named process",
            delta=_delta(
                attribution, stats.attribution_coverage(previous_flows), period,
                higher_is_bad=False, waiting="n/a, waiting for process history",
            ),
            help="Share of observed bytes attributed to a named application.",
        ),
    ]
    if detailed:
        ui.kpi_row(kpi_items)
    else:
        ui.kpi_row(kpi_items[:4])

    protocol = pd.DataFrame(columns=["proto", "bytes"])
    services = pd.DataFrame(columns=["service", "bytes"])
    if not df.empty:
        protocol = (
            df.groupby("proto", dropna=False)["total"].sum()
            .rename("bytes").reset_index()
        )
        services = (
            df.groupby("service", dropna=False)["total"].sum()
            .rename("bytes").reset_index()
        )

    first, second = st.columns(2)
    with first:
        if protocol.empty:
            with st.container(border=True, key="nwcard_an_proto_empty"):
                st.markdown("**Which protocols carried the most bytes?**")
                ui.empty("n/a, waiting for captured traffic.")
        else:
            protocol["size_label"] = protocol["bytes"].map(ui.size)
            fig = px.bar(
                protocol, x="proto", y="bytes", color="proto",
                color_discrete_map={
                    "TCP": ui.BLUE, "UDP": ui.TEAL, "ICMP": "#94A3B8",
                },
                labels={"proto": "Protocol", "bytes": "Captured bytes"},
                custom_data=["size_label"],
            )
            fig.update_traces(
                hovertemplate="%{x}<br>%{customdata[0]}<extra></extra>"
            )
            ui.card(
                "Which protocols carried the most bytes?",
                _byte_axis(fig, protocol["bytes"]),
                "an_proto", note="captured bytes",
                how="ICMP is shown separately; ICMP rows use destination port 0.",
            )
    with second:
        if services.empty:
            with st.container(border=True, key="nwcard_an_mix_empty"):
                st.markdown("**Which services make up the traffic mix?**")
                ui.empty("n/a, waiting for captured traffic.")
        else:
            mix = ui.top_other(services, "service", "bytes", 7)
            mix["size_label"] = mix["bytes"].map(ui.size)
            fig = px.pie(
                mix, names="service", values="bytes", hole=0.58,
                custom_data=["size_label"],
            )
            fig.update_traces(
                textinfo="none",
                hovertemplate="%{label}<br>%{customdata[0]}<extra></extra>",
            )
            ui.card(
                "Which services make up the traffic mix?",
                fig, "an_mix", legend=True, note="by captured bytes",
                how="QUIC is UDP traffic on port 443; ICMP has its own service category.",
            )

    first, second = st.columns([3, 2])
    with first:
        bucket_seconds = max(10, seconds // 240)
        volume = store.get_traffic_series(seconds, bucket_seconds, end_ts=now)
        if volume.empty:
            with st.container(border=True, key="nwcard_an_volume_empty"):
                st.markdown("**When did traffic volume rise?**")
                ui.empty("n/a, waiting for traffic buckets.")
        else:
            volume["time"] = pd.to_datetime(
                volume["bucket"], unit="s", utc=True
            ).dt.tz_convert(LOCAL_TZ)
            factor, rate_unit = ui.rate_factor()
            volume["rate"] = (
                volume["bytes_up"] + volume["bytes_down"]
            ) / bucket_seconds * factor
            ui.card(
                "When did traffic volume rise?",
                px.area(
                    volume, x="time", y="rate",
                    labels={"time": "Local time", "rate": rate_unit},
                    color_discrete_sequence=[ui.TEAL],
                ),
                "an_volume", note=f"{bucket_seconds}-second average in {rate_unit}",
                how="Higher values mean more bytes moved in that time bucket.",
            )
    with second:
        if alerts.empty:
            with st.container(border=True, key="nwcard_an_alerts_empty"):
                st.markdown("**Which alert kinds and severities were recorded?**")
                ui.empty("None detected in this window.")
        else:
            alert_summary = (
                alerts.groupby(["kind", "severity"], dropna=False)["count"]
                .sum().reset_index()
            )
            severity_colors = {
                "info": ui.BLUE, "warn": ui.AMBER, "high": ui.RED,
            }
            fig = px.bar_polar(
                alert_summary, theta="kind", r="count", color="severity",
                color_discrete_map=severity_colors,
                labels={"kind": "Alert kind", "count": "Alerts"},
            )
            ui.card(
                "Which alert kinds and severities were recorded?",
                fig, "an_alert_polar", legend=True, note="recorded alerts",
                how="Each sector is an alert kind; colour indicates severity.",
            )

    first, second = st.columns(2)
    with first:
        if risk.empty:
            with st.container(border=True, key="nwcard_an_risk"):
                st.markdown("**Which destinations are riskiest?**")
                ui.empty(
                    "None detected in this window." if not df.empty
                    else "n/a, waiting for captured traffic."
                )
        else:
            st.markdown("**Which destinations are riskiest?**")
            st.caption("Evidence score combines observed destination behavior and recorded alerts.")
            country_codes = {}
            if "dst_ip" in df and "country_code" in df:
                country_codes = (
                    df[["dst_ip", "country_code"]]
                    .dropna()
                    .drop_duplicates("dst_ip")
                    .set_index("dst_ip")["country_code"]
                    .to_dict()
                )
            ui.table(
                ["Risk", "Destination", "Country", "Category", "Bytes", "Reasons"],
                [[
                    ui.risk_circle(int(row.risk)),
                    ui.mono(row.dest),
                    f"{ui.flag(country_codes.get(row.ip, ''))} "
                    f"{ui.esc(row.country or 'n/a, waiting for enrichment')}",
                    ui.esc(row.category or "Unclassified"),
                    f"↑ {ui.mono(ui.size(row.bytes_up))} / ↓ {ui.mono(ui.size(row.bytes_down))}",
                    ui.esc(", ".join(row.reasons) or "No additional evidence"),
                ] for row in risk.itertuples()]
            )
            st.markdown(
                '<div class="nw-how">Risk is an evidence score from 1 to 10, not a verdict.</div>',
                unsafe_allow_html=True,
            )
    with second:
        app_totals = (
            df.groupby("process", dropna=False)["total"].sum()
            .nlargest(10).sort_values().reset_index()
            if not df.empty else pd.DataFrame(columns=["process", "total"])
        )
        if app_totals.empty:
            with st.container(border=True, key="nwcard_an_rank_empty"):
                st.markdown("**Which applications moved the most data?**")
                ui.empty("n/a, waiting for application-attributed traffic.")
        else:
            app_totals["size_label"] = app_totals["total"].map(ui.size)
            fig = px.bar(
                app_totals, x="total", y="process", orientation="h",
                labels={"total": "Captured bytes", "process": "Application"},
                color_discrete_sequence=[ui.BLUE],
                custom_data=["size_label"],
            )
            fig.update_traces(
                hovertemplate="%{y}<br>%{customdata[0]}<extra></extra>"
            )
            ui.card(
                "Which applications moved the most data?",
                _byte_axis(fig, app_totals["total"], axis="x"),
                "an_rank", note="captured bytes",
                how="Bars rank total observed uploads and downloads.",
            )

    if not detailed:
        ui.footer()
        return

    first, second = st.columns(2)
    with first:
        app_traffic = (
            df.groupby("process", dropna=False)[["bytes_up", "bytes_down"]].sum()
            if not df.empty else pd.DataFrame(columns=["bytes_up", "bytes_down"])
        )
        if app_traffic.empty:
            with st.container(border=True, key="nwcard_an_updown_empty"):
                st.markdown("**Which applications upload versus download?**")
                ui.empty("n/a, waiting for application-attributed traffic.")
        else:
            top = (
                app_traffic.assign(total=app_traffic.sum(axis=1))
                .nlargest(8, "total").drop(columns="total").reset_index()
            )
            long = top.melt(
                id_vars="process", var_name="direction", value_name="bytes"
            )
            long["direction"] = long["direction"].map({
                "bytes_up": "Upload", "bytes_down": "Download",
            })
            long["size_label"] = long["bytes"].map(ui.size)
            fig = px.bar(
                long, x="process", y="bytes", color="direction",
                barmode="group",
                labels={"process": "Application", "bytes": "Captured bytes"},
                color_discrete_map={"Upload": ui.PURPLE, "Download": ui.BLUE},
                custom_data=["direction", "size_label"],
            )
            fig.update_traces(
                hovertemplate="%{x}<br>%{customdata[0]}: %{customdata[1]}<extra></extra>"
            )
            ui.card(
                "Which applications upload versus download?",
                _byte_axis(fig, long["bytes"]),
                "an_updown", legend=True, note="captured bytes",
                how="Slate is upload; ink is download.",
            )
    with second:
        ratios = stats.upload_ratio_by_app(df).head(10)
        ratios = ratios[ratios["upload_download_ratio"].notna()]
        if ratios.empty:
            with st.container(border=True, key="nwcard_an_ratio_empty"):
                st.markdown("**Which applications send more than they receive?**")
                ui.empty("n/a, waiting for applications with upload and download data.")
        else:
            ui.card(
                "Which applications send more than they receive?",
                px.bar(
                    ratios.sort_values("upload_download_ratio"),
                    x="upload_download_ratio", y="process", orientation="h",
                    labels={
                        "upload_download_ratio": "Upload / download ratio",
                        "process": "Application",
                    },
                    color_discrete_sequence=[ui.PURPLE],
                ),
                "an_upload_ratio", note="upload bytes per download byte",
                how="Only applications with observed downloads have a finite ratio.",
            )

    first, second = st.columns(2)
    with first:
        if encrypted is None or unencrypted is None:
            with st.container(border=True, key="nwcard_an_encryption_empty"):
                st.markdown("**How much traffic used encrypted versus unencrypted ports?**")
                ui.empty("n/a, waiting for destination port data.")
        else:
            encrypted_mix = pd.DataFrame({
                "type": ["Encrypted (port 443)", "HTTP (port 80)", "Other ports"],
                "share": [
                    encrypted, unencrypted, max(0.0, 1.0 - encrypted - unencrypted),
                ],
            })
            fig = px.pie(
                encrypted_mix, names="type", values="share", hole=0.58,
                color="type",
                color_discrete_map={
                    "Encrypted (port 443)": ui.BLUE,
                    "HTTP (port 80)": ui.AMBER,
                    "Other ports": ui.TEAL,
                },
            )
            fig.update_traces(hovertemplate="%{label}: %{percent}<extra></extra>")
            ui.card(
                "How much traffic used encrypted versus unencrypted ports?",
                fig,
                "an_encryption", legend=True, note="share of observed bytes",
                how="Port 443 is treated as encrypted; port 80 is unencrypted HTTP.",
            )
    with second:
        if not home_country:
            with st.container(border=True, key="nwcard_an_domestic_empty"):
                st.markdown("**Is traffic domestic or international?**")
                ui.empty("n/a, home country not detected yet")
        else:
            domestic = stats.domestic_share(df, home_country=home_country)
            if domestic is None:
                with st.container(border=True, key="nwcard_an_domestic_unknown"):
                    st.markdown("**Is traffic domestic or international?**")
                    ui.empty("n/a, waiting for destination country data.")
            else:
                country_mix = pd.DataFrame({
                    "scope": ["Domestic", "International"],
                    "share": [domestic, max(0.0, 1.0 - domestic)],
                })
                fig = px.pie(
                    country_mix, names="scope", values="share", hole=0.58,
                    color="scope",
                    color_discrete_map={
                        "Domestic": ui.TEAL, "International": ui.PURPLE,
                    },
                )
                fig.update_traces(hovertemplate="%{label}: %{percent}<extra></extra>")
                ui.card(
                    "Is traffic domestic or international?",
                    fig,
                    "an_domestic", legend=True,
                    note=f"home country: {ui.esc(home_country)}",
                    how="Shares include only destinations with known country data.",
                )

    first, second = st.columns(2)
    with first:
        category = stats.tracker_share_by_category(df)
        if category.empty:
            with st.container(border=True, key="nwcard_an_tracker_empty"):
                st.markdown("**Which tracker categories received traffic?**")
                ui.empty(
                    "n/a, waiting for destination classification."
                    if not df.empty and df["is_tracker"].isna().any()
                    else "None detected in this window."
                )
        else:
            category["size_label"] = category["bytes"].map(ui.size)
            fig = px.bar(
                category, x="category", y="bytes", color="category",
                labels={"category": "Tracker category", "bytes": "Captured bytes"},
                color_discrete_map=ui.CATEGORY_COLOR,
                custom_data=["size_label"],
            )
            fig.update_traces(
                hovertemplate="%{x}<br>%{customdata[0]}<extra></extra>"
            )
            ui.card(
                "Which tracker categories received traffic?",
                _byte_axis(fig, category["bytes"]),
                "an_tracker", note="captured bytes",
                how="Bars show traffic to destinations currently classified as trackers.",
            )
    with second:
        with st.container(border=True, key="nwcard_an_newdest"):
            st.markdown("**Which destinations were first seen in the last hour?**")
            if new_destination_count is None:
                ui.empty("n/a, waiting for flow history.")
            elif new_destinations.empty:
                ui.empty("None detected in the last hour.")
            else:
                ui.table(
                    ["Destination IP", "First seen"],
                    [[
                        ui.mono(row.dst_ip),
                        ui.mono(datetime.fromtimestamp(
                            row.first_seen, LOCAL_TZ
                        ).strftime("%Y-%m-%d %H:%M:%S")),
                    ] for row in new_destinations.head(10).itertuples()]
                )
                if len(new_destinations) > 10:
                    st.caption(f"Showing 10 of {len(new_destinations)} new destinations.")

    with st.container(border=True, key="nwcard_an_hourly"):
        st.markdown("**When do I use the most data?**")
        heatmap = stats.hourly_heatmap()
        if heatmap.empty:
            ui.empty("n/a, waiting for retained flow history.")
        else:
            heatmap_kb = heatmap / 1024
            ui.card(
                "Which applications are busiest by local hour?",
                px.imshow(
                    heatmap_kb,
                    aspect="auto",
                    labels={"x": "Local hour", "y": "Application", "color": "KB"},
                    color_continuous_scale=[[0, ui.CARD], [1, ui.TEAL]],
                ),
                "an_hour", note="up to 30 days of hourly rollups",
                how="Brighter cells represent more observed KB for an application at that local hour.",
            )

    if privacy is None:
        with st.container(border=True, key="nwcard_an_privacy_empty"):
            st.markdown("**What is the overall privacy score?**")
            ui.empty("n/a, waiting for classified traffic and destination data.")
    else:
        privacy_cols = st.columns([1, 2])
        with privacy_cols[0]:
            st.markdown("**What is the overall privacy score?**")
            st.metric("Privacy score", f"{privacy['score']} / 100 · {privacy['grade']}")
            st.progress(privacy["score"] / 100)
        with privacy_cols[1]:
            rows = []
            if not app_privacy.empty:
                rows = [[
                    ui.esc(row.process),
                    (
                        f"{ui.esc(row.score)}/100 {ui.bar(row.score, ui.TEAL)}"
                        if pd.notna(row.score) else "n/a"
                    ),
                    ui.esc(row.grade or "n/a"),
                    _readable_share(
                        row.parts.get("tracker_share") if row.parts else None,
                        "tracker classification",
                    ),
                    _readable_share(_app_encrypted_share(df, row.process), "port data"),
                    ui.esc(str(row.destinations) if pd.notna(row.destinations) else "n/a"),
                    ui.esc(_largest_privacy_deduction(row.parts)),
                ] for row in app_privacy.itertuples()]
            if rows:
                st.markdown("**How do application privacy scores compare?**")
                ui.table(
                    ["Application", "Score", "Grade", "Tracker", "Encrypted",
                     "Destinations", "Largest deduction"],
                    rows,
                )
                excluded = int(app_privacy["unclassified_bytes"].fillna(0).sum())
                st.caption(
                    "Unclassified flow bytes excluded from per-app tracker-share scoring: "
                    f"{ui.size(excluded)}."
                )
            else:
                ui.empty("n/a, waiting for applications with at least 10 KB of traffic.")

    protocol_report = [
        {"name": str(row.proto), "bytes": float(row.bytes)}
        for row in protocol.itertuples()
    ]
    risk_report = [{
        "destination": str(row.dest),
        "ip": str(row.ip),
        "country": str(row.country or ""),
        "category": str(row.category or "Unclassified"),
        "risk": int(row.risk),
        "bytes_up": float(row.bytes_up),
        "bytes_down": float(row.bytes_down),
        "reasons": [str(reason) for reason in row.reasons],
    } for row in risk.itertuples()]
    app_grade_report = [{
        "process": str(row.process),
        "score": float(row.score) if pd.notna(row.score) else None,
        "grade": str(row.grade) if pd.notna(row.grade) else "n/a",
        "tracker_share": (
            row.parts.get("tracker_share") if row.parts else None
        ),
        "encrypted_share": _app_encrypted_share(df, row.process),
        "destinations": int(row.destinations) if pd.notna(row.destinations) else None,
        "unclassified_bytes": (
            float(row.unclassified_bytes)
            if pd.notna(row.unclassified_bytes) else None
        ),
    } for row in app_privacy.itertuples()] if not app_privacy.empty else []
    alert_report = []
    if not alerts.empty:
        alert_report = [
            {"kind": str(row.kind), "severity": str(row.severity), "count": int(row.count)}
            for row in alerts.groupby(["kind", "severity"], dropna=False)
            ["count"].sum().reset_index().itertuples()
        ]
    displayed_kpis = [{
        "name": item["title"],
        "value": "n/a" if item["value"] is None else str(item["value"]),
    } for item in kpi_items]
    report_data = {
        "window_name": window_name,
        "range_start": datetime.fromtimestamp(cutoff, LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S %Z"),
        "range_end": datetime.fromtimestamp(now, LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S %Z"),
        "insights": insights,
        "kpis": displayed_kpis,
        "protocols": protocol_report,
        "risks": risk_report,
        "privacy": privacy,
        "app_privacy": app_grade_report,
        "alerts": alert_report,
        "alert_total": int(alerts["count"].sum()) if not alerts.empty else 0,
        "limits": ui.LIMITS,
    }
    with st.container(border=True, key="nwcard_an_export"):
        st.markdown("**Would you like to export this analytics window?**")
        st.caption(
            "Prepare captures a snapshot of the displayed window. Download the prepared "
            "snapshot after it is ready."
        )
        if st.button("Prepare PDF", key="an_prepare_pdf"):
            with st.spinner("Preparing the PDF report..."):
                st.session_state["an_pdf_bytes"] = _cached_pdf(window_name, report_data)
                st.session_state["an_pdf_window"] = window_name
                st.session_state["an_pdf_range"] = (
                    f"{report_data['range_start']} to {report_data['range_end']}"
                )
        if (
            st.session_state.get("an_pdf_window") == window_name
            and st.session_state.get("an_pdf_bytes")
        ):
            st.download_button(
                "Export PDF",
                data=st.session_state["an_pdf_bytes"],
                file_name=f"netwatch-analytics-{window_name.replace(' ', '-')}.pdf",
                mime="application/pdf",
                key="an_download_pdf",
            )
            st.caption(
                "Prepared snapshot: "
                f"{st.session_state.get('an_pdf_range', 'time range unavailable')}."
            )

    ui.footer()


def _largest_privacy_deduction(parts):
    """Names the largest measured deduction from an application's privacy score."""
    if not isinstance(parts, dict):
        return "n/a, waiting for score inputs"
    deductions = [
        ("trackers", parts.get("tracker_penalty")),
        ("unencrypted HTTP", parts.get("unencrypted_penalty")),
        ("countries", parts.get("country_penalty")),
        ("unattributed traffic", parts.get("unattributed_penalty")),
    ]
    measured = [(name, value) for name, value in deductions if value is not None]
    return max(measured, key=lambda item: item[1])[0] if measured else "n/a"


def _header_controls():
    """Render the Analytics time window in the page-header control row."""
    window_name = st.session_state.get("an_window", "15 min")
    if window_name not in WINDOWS:
        window_name = "15 min"
    st.radio(
        "Time range",
        options=list(WINDOWS),
        index=list(WINDOWS).index(window_name),
        horizontal=True,
        key="an_window",
    )


ui.page_header(
    "Analytics",
    "Protocols, application rankings, risk evidence and time patterns from live capture.",
    controls=_header_controls,
)
st.fragment(analytics_view, run_every=5 if live else None)()
