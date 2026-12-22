"""Page 1 - Live Traffic. Real captured flows only (store.get_flows); nothing is simulated."""
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_plotly_events import plotly_events

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import store  # noqa: E402
import ui  # noqa: E402

ui.setup("Live Traffic")

REFRESH_SECONDS = 3
LOCAL_TZ = datetime.now().astimezone().tzinfo
WINDOWS = {"1 min": 60, "5 min": 300, "15 min": 900, "30 min": 1800, "1 hour": 3600}
BUCKET_S = {60: 5, 300: 10, 900: 30, 1800: 60, 3600: 60}
PORT_NAMES = {53: "DNS", 80: "HTTP", 443: "HTTPS", 123: "NTP", 22: "SSH",
              853: "DNS over TLS", 8080: "HTTP (alt)", 5353: "mDNS"}
ENCRYPTED_PORTS = {443, 853, 22, 993, 995, 465, 587, 5223}   # HTTPS, QUIC, DoT, SSH, secure mail
PLAIN_PORTS = {80, 8080, 21, 23, 110, 143}                     # HTTP, FTP, Telnet, plain mail
RATE_S = 30                                                    # "live" rate = last 30 seconds
human = ui.human


@st.cache_data(ttl=10)
def app_choices():
    df = store.get_flows(since_seconds=3600)
    return sorted(df["process"].dropna().astype(str).unique().tolist()) if not df.empty else []


def load(window_s):
    """Real captured flows for the chosen window, with helper columns and sidebar filters applied."""
    df = store.get_flows(since_seconds=window_s)
    if df.empty:
        return df
    for col in ("domain", "country", "country_code", "continent", "region", "city", "lat", "lon", "asn",
                "org", "isp", "connection_domain", "is_tracker", "category"):
        if col not in df.columns:
            df[col] = np.nan
    for col in ("bytes_up", "bytes_down", "window_start"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    df["tracker_known"] = df["is_tracker"].notna()
    df["is_tracker"] = pd.to_numeric(df["is_tracker"], errors="coerce").fillna(0)
    df["total"] = df["bytes_up"] + df["bytes_down"]
    df["tracker_bytes"] = df["total"] * df["is_tracker"]
    df["tracker_state"] = np.select(
        [df["tracker_known"] & (df["is_tracker"] == 1), df["tracker_known"] & (df["is_tracker"] == 0)],
        ["Known tracker", "Not identified as a known tracker"], default="Unclassified")
    df["time"] = pd.to_datetime(df["window_start"], unit="s", utc=True).dt.tz_convert(LOCAL_TZ)
    df["process"] = df["process"].fillna("unknown").astype(str)
    df["dst_ip"] = df["dst_ip"].fillna("Unknown").astype(str)
    dest = df["domain"].fillna("").astype(str).str.strip()
    df["dest"] = dest.where(~dest.isin(["", "nan", "None"]), df["dst_ip"])

    ports = pd.to_numeric(df["dst_port"], errors="coerce")
    svc = ports.map(PORT_NAMES).astype(object)
    svc.loc[(ports == 443) & (df["proto"].astype(str).str.upper() == "UDP")] = "QUIC (HTTP/3)"
    df["service"] = svc.fillna("Other " + df["proto"].fillna("Unknown").astype(str))

    apps = st.session_state.get("lt_apps", [])
    if apps:
        df = df[df["process"].isin(apps)]
    if not st.session_state.get("lt_unknown", True):
        df = df[df["process"].str.lower() != "unknown"]
    if st.session_state.get("lt_trackers", False):
        df = df[df["is_tracker"] == 1]
    return df.copy()


def split_bulk(df, limit_mb):
    """
    Separates bulk transfers: an application-destination pair that moved more than limit_mb
    in the loaded period (for example one system update). Returns (kept, hidden_summary).
    """
    pair_total = df.groupby(["process", "dest"])["total"].transform("sum")
    bulk = pair_total >= limit_mb * 1024 * 1024
    hidden = (df[bulk].groupby(["process", "dest"])["total"].sum()
              .sort_values(ascending=False).reset_index())
    return df[~bulk].copy(), hidden


def tracker_label(row_cat, is_tracker, known):
    if not known:
        return ui.badge("Unclassified", ui.AMBER)
    if is_tracker:
        cat = row_cat if row_cat in ui.CATEGORY_COLOR else "Other"
        return ui.badge(cat, ui.CATEGORY_COLOR[cat])
    return f"<span style='color:{ui.MUTED}'>—</span>"


def insights(df, window_label, hidden):
    """3 or 4 plain-English sentences built from the captured flows in the window."""
    lines = []
    total = df["total"].sum()
    if total <= 0:
        return lines

    apps = df.groupby("process").agg(total=("total", "sum"), dests=("dst_ip", "nunique"),
                                     trk=("is_tracker", "sum")).sort_values("total", ascending=False)
    top_app, a = apps.index[0], apps.iloc[0]
    trk_dests = df[(df["process"] == top_app) & (df["is_tracker"] == 1)]["dst_ip"].nunique()
    trk_text = ("none are known trackers" if trk_dests == 0
                else f"{trk_dests} {'is a known tracker' if trk_dests == 1 else 'are known trackers'}")
    lines.append(f"<b>{ui.esc(top_app)}</b> used the most data: {human(a['total'])} "
                 f"({ui.pct(a['total'], total):.0f}% of all traffic) with {int(a['dests'])} "
                 f"destination{'s' if int(a['dests']) != 1 else ''} "
                 f"in the last {window_label}; {trk_text}.")

    down = df["bytes_down"].sum()
    if down > 0:
        src = df.groupby("dest").agg(d=("bytes_down", "sum"), city=("city", "first"),
                                     country=("country", "first")).sort_values("d", ascending=False)
        share = ui.pct(src.iloc[0]["d"], down)
        if share >= 40:
            where = src.iloc[0]["city"] if isinstance(src.iloc[0]["city"], str) else src.iloc[0]["country"]
            where = f" ({ui.esc(where)})" if isinstance(where, str) and where else ""
            lines.append(f"{share:.0f}% of your downloaded data came from one source: "
                         f"<b>{ui.esc(src.index[0])}</b>{where}.")

    trk = df[df["is_tracker"] == 1]
    if not trk.empty:
        by = trk.groupby(["process", "category"]).size().sort_values(ascending=False)
        (p, cat), n = by.index[0], int(by.iloc[0])
        cat = str(cat).lower() if isinstance(cat, str) and cat in ui.CATEGORY_COLOR else "tracker"
        lines.append(f"<b>{ui.esc(p)}</b> contacted {cat} servers {n} time{'s' if n != 1 else ''} "
                     f"({human(trk[trk['process'] == p]['total'].sum())}).")
    elif df["tracker_known"].any():
        lines.append("No known trackers were contacted in this window.")

    ports = pd.to_numeric(df["dst_port"], errors="coerce")
    enc, plain = df.loc[ports.isin(ENCRYPTED_PORTS), "total"].sum(), df.loc[ports.isin(PLAIN_PORTS), "total"].sum()
    text = f"{ui.pct(enc, total):.0f}% of the data travelled encrypted (HTTPS, QUIC, SSH)"
    text += (f", and {ui.pct(plain, total):.1f}% over unencrypted HTTP." if plain > 0
             else "; none went over unencrypted HTTP.")
    lines.append(text)

    if hidden is not None and not hidden.empty:
        h = hidden.iloc[0]
        lines.insert(1, f"Hidden as bulk: <b>{ui.esc(h['dest'])}</b> via {ui.esc(h['process'])} "
                        f"({human(h['total'])}). Switch off 'Hide bulk downloads' to include it.")
    return lines[:4]


def ranked(name_header, rows, color, key):
    """Ranked bar list. rows: list of (name, value_bytes, extra_text)."""
    if not rows:
        ui.empty()
        return
    top = max(r[1] for r in rows) or 1
    ui.table([name_header, "", "Data"], [
        [ui.esc(n), ui.bar(100 * v / top, color),
         f"<b>{human(v)}</b><br><span style='color:{ui.MUTED};font-size:.75rem'>{extra}</span>"]
        for n, v, extra in rows])


def render_traffic_explorer(df):
    st.markdown("**Who gets your data?**")
    st.caption("Each block is one destination, coloured by the application that talked to it. Larger blocks mean "
               "more data. Orange blocks are known trackers. Click a block to inspect it.")

    tm = (df.groupby(["process", "dest"], dropna=False)
          .agg(total=("total", "sum"), upload=("bytes_up", "sum"), download=("bytes_down", "sum"),
               flow_count=("dst_ip", "count"), ip_count=("dst_ip", "nunique"),
               tracker_known=("tracker_known", "max"), tracker=("is_tracker", "max"))
          .reset_index())
    tm = tm[tm["total"] > 0].nlargest(45, "total").copy()
    if tm.empty:
        st.info("There is no traffic in this time window.")
        return
    tm["tracker_state"] = np.select(
        [tm["tracker_known"] & (tm["tracker"] == 1), tm["tracker_known"] & (tm["tracker"] == 0)],
        ["Known tracker", "Not identified as a known tracker"], default="Unclassified")
    tm["colour_key"] = np.where(tm["tracker_state"] == "Known tracker", "Known tracker", tm["process"])
    tm["tile_label"] = tm["dest"].astype(str) + "<br>" + tm["process"].astype(str)
    for col in ("total", "upload", "download"):
        tm[f"{col}_txt"] = tm[col].map(human)

    fig = px.treemap(
        tm, path=[px.Constant("Captured traffic"), "tile_label"], values="total", color="colour_key",
        color_discrete_sequence=["#E8E4D9", "#D8D4C8", "#C5C1B6", "#A39D92", "#8A867B"],
        color_discrete_map={"Known tracker": ui.ORANGE, "(?)": "rgba(0,0,0,0)"},
        custom_data=["process", "dest", "total_txt", "upload_txt", "download_txt", "flow_count", "ip_count",
                     "tracker_state"])
    fig.update_traces(
        textinfo="label", textposition="middle center", textfont=dict(size=12, color="#1F1E1B"),
        marker=dict(line=dict(width=2, color=ui.CARD)), root_color="rgba(0,0,0,0)",
        tiling=dict(pad=3, packing="squarify"),
        hovertemplate=("<b>%{customdata[0]}</b><br>Destination: %{customdata[1]}<br>"
                       "Total traffic: %{customdata[2]}<br>Uploaded: %{customdata[3]}<br>"
                       "Downloaded: %{customdata[4]}<br>Flow records: %{customdata[5]}<br>"
                       "Remote IPs: %{customdata[6]}<br>Classification: %{customdata[7]}<extra></extra>"))
    fig.update_layout(height=490, margin=dict(l=5, r=5, t=10, b=5), paper_bgcolor="rgba(0,0,0,0)",
                      font=dict(family="Archivo, Segoe UI, sans-serif", color="#1F1E1B"),
                      hoverlabel=dict(
                          bgcolor="#FAF8F3",
                          bordercolor="#DCD8CC",
                          font=dict(color="#1F1E1B", family="JetBrains Mono, Consolas, monospace", size=12),
                          align="left",
                          namelength=-1,
                      ),
                      uniformtext=dict(minsize=9, mode="hide"))

    clicked = plotly_events(ui.legacy_fig(fig), click_event=True, select_event=False, hover_event=False,
                            override_height=490, override_width="100%", key="lt_treemap_clicks")
    sel_p = st.session_state.get("lt_selected_process")
    sel_d = st.session_state.get("lt_selected_dest")
    if clicked:
        custom = clicked[-1].get("customdata")
        if custom and len(custom) >= 2:
            sel_p, sel_d = str(custom[0]), str(custom[1])
            st.session_state["lt_selected_process"], st.session_state["lt_selected_dest"] = sel_p, sel_d
    if sel_p is None or tm[(tm["process"] == sel_p) & (tm["dest"] == sel_d)].empty:
        sel_p, sel_d = str(tm.iloc[0]["process"]), str(tm.iloc[0]["dest"])
        st.session_state["lt_selected_process"], st.session_state["lt_selected_dest"] = sel_p, sel_d

    row = tm[(tm["process"] == sel_p) & (tm["dest"] == sel_d)].iloc[0]
    detail = df[(df["process"] == sel_p) & (df["dest"] == sel_d)]
    up, down = detail["bytes_up"].sum(), detail["bytes_down"].sum()

    st.markdown("---")
    head, tag = st.columns([3, 1])
    head.markdown(f"#### {sel_d}")
    head.caption(f"Application: **{sel_p}**")
    state = row["tracker_state"]
    colour = {"Known tracker": ui.RED, "Not identified as a known tracker": ui.GREEN}.get(state, ui.AMBER)
    tag.markdown(f"<div style='text-align:right;padding-top:10px'>{ui.badge(state, colour)}</div>",
                 unsafe_allow_html=True)
    ui.kpi_row([dict(title="Total traffic", value=human(up + down), color=ui.BLUE, note="selected connection"),
                dict(title="Uploaded", value=human(up), color=ui.PURPLE, note="sent from this laptop"),
                dict(title="Downloaded", value=human(down), color=ui.GREEN, note="received"),
                dict(title="Flow records", value=f"{len(detail):,}", color=ui.TEAL, note="captured windows")])

    comp = pd.DataFrame({"Direction": ["Upload", "Download"], "KB": [up / 1024, down / 1024],
                         "Size": [human(up), human(down)]})
    bar = px.bar(comp, x="KB", y="Direction", orientation="h", color="Direction", text="Size",
                 color_discrete_map={"Upload": ui.PURPLE, "Download": ui.GREEN}, custom_data=["Size"])
    bar.update_traces(textposition="outside", hovertemplate="%{y}: %{customdata[0]}<extra></extra>")
    ui.style(bar, 160)
    bar.update_layout(margin=dict(l=0, r=90, t=10, b=0))
    st.plotly_chart(bar, key="lt_selected_direction")

    st.markdown("**Remote endpoints**")
    ips = (detail.groupby("dst_ip")
           .agg(upload=("bytes_up", "sum"), download=("bytes_down", "sum"), country=("country", "first"),
                city=("city", "first"), isp=("isp", "first"), port=("dst_port", "first"),
                protocol=("proto", "first"))
           .reset_index().sort_values(["upload", "download"], ascending=False))
    ips["Upload"], ips["Download"] = ips["upload"].map(human), ips["download"].map(human)
    st.dataframe(ips.rename(columns={"dst_ip": "Remote IP", "country": "Country", "city": "City", "isp": "ISP",
                                     "port": "Port", "protocol": "Protocol"})
                 [["Remote IP", "Country", "City", "ISP", "Port", "Protocol", "Upload", "Download"]],
                 hide_index=True)
    st.caption("Figures come from captured flow records in the selected window. IP locations are approximate.")


def live_view():
    window_label = st.session_state.get("lt_window", "5 min")
    window_s = WINDOWS[window_label]
    now = time.time()
    both = load(2 * window_s)                         # current window plus the one before, for deltas
    if both.empty:
        st.info("No traffic to show. Make sure the backend is running (sudo .venv/bin/python run_backend.py "
                "on Linux, run_backend.py as Administrator on Windows), use the internet for a few seconds, "
                "and check your filters.")
        ui.footer()
        return

    hidden = None
    if st.session_state.get("lt_hide_bulk", False):
        both, hidden = split_bulk(both, st.session_state.get("lt_bulk_mb", 50))
    df = both[both["window_start"] >= now - window_s].copy()
    prev = both[both["window_start"] < now - window_s]
    if df.empty:
        ui.status(False)
        ui.empty("Everything in this window was hidden as a bulk download, or there was no traffic.")
        ui.footer()
        return
    ui.status(now - df["window_start"].max() < 20)

    ui.insight(insights(df, window_label, hidden))
    ui.how_to_read(
        "- **Speed cards** show the last 30 seconds; the line under them compares with the 30 seconds before.\n"
        "- **Data moved, Connections, Applications** cover the whole time window chosen in the sidebar, "
        f"compared with the {window_label} before it.\n"
        "- **Top hosts** are the remote servers that moved the most data. *Speed now* is their rate over "
        "the last 30 seconds, blank if they went quiet.\n"
        "- A **connection** is one application talking to one server on one port.\n"
        "- **Orange** always means a known tracker. Switch the unit (KB/s or Mbps) in the sidebar.\n"
        "- One big download (an update, a game) can hide everything else: use **Hide bulk downloads**.")

    recent = df[df["window_start"] >= now - RATE_S]
    before = both[(both["window_start"] < now - RATE_S) & (both["window_start"] >= now - 2 * RATE_S)]
    total_bytes, prev_bytes = df["total"].sum(), prev["total"].sum()
    tracker_bytes = df.loc[df["is_tracker"] == 1, "total"].sum()
    known = df["tracker_known"].any()
    conn_cols = ["process", "dst_ip", "dst_port", "proto"]
    conns, prev_conns = len(df[conn_cols].drop_duplicates()), len(prev[conn_cols].drop_duplicates())
    period = f"previous {window_label}"
    g = df.groupby(pd.Grouper(key="time", freq=f"{BUCKET_S[window_s]}s"))
    ui.kpi_row([
        dict(title="Download speed", value=ui.rate(recent["bytes_down"].sum() / RATE_S),
             series=g["bytes_down"].sum(), color=ui.GREEN, note="last 30 seconds",
             delta=ui.delta(recent["bytes_down"].sum(), before["bytes_down"].sum(), "previous 30 s"),
             help="How fast data is arriving at this laptop right now."),
        dict(title="Upload speed", value=ui.rate(recent["bytes_up"].sum() / RATE_S),
             series=g["bytes_up"].sum(), color=ui.PURPLE, note="last 30 seconds",
             delta=ui.delta(recent["bytes_up"].sum(), before["bytes_up"].sum(), "previous 30 s"),
             help="How fast this laptop is sending data out right now."),
        dict(title="Data moved", value=human(total_bytes), series=g["total"].sum(), color=ui.BLUE,
             note=f"{human(df['bytes_down'].sum())} down · {human(df['bytes_up'].sum())} up",
             delta=ui.delta(total_bytes, prev_bytes, period), help=ui.term("Upload / Download")),
        dict(title="Connections", value=f"{conns:,}", series=g["dst_ip"].nunique(), color=ui.AMBER,
             note=f"to {df['dst_ip'].nunique():,} destinations", delta=ui.delta(conns, prev_conns, period),
             help="One application talking to one server on one port counts as one connection."),
        dict(title="Applications", value=f"{df['process'].nunique():,}", series=g["process"].nunique(),
             color=ui.TEAL, note=f"{df['process'].nunique():,} programs used the network",
             delta=ui.delta(df["process"].nunique(), prev["process"].nunique(), period),
             help=ui.term("Unknown application")),
        dict(title="Known tracker traffic", value=f"{ui.pct(tracker_bytes, total_bytes):.1f}%" if known else None,
             series=g["tracker_bytes"].sum(), color=ui.RED,
             note=(f"{human(tracker_bytes)} to {df.loc[df['is_tracker'] == 1, 'dst_ip'].nunique()} tracker servers"
                   if known else "waiting for enrichment"),
             delta=(ui.delta(tracker_bytes, prev.loc[prev["is_tracker"] == 1, "total"].sum(), period,
                             higher_is_bad=True) if known else ""),
             help=ui.term("Tracker")),
    ])

    tab_over, tab_apps, tab_dest = st.tabs(["Overview", "Applications", "Destinations"])

    with tab_over:
        factor, unit = ui.rate_factor()
        b = BUCKET_S[window_s]
        ts = (df.set_index("time")[["bytes_down", "bytes_up"]].resample(f"{b}s").sum() * factor / b).reset_index()
        ts = ts.rename(columns={"bytes_down": "Download", "bytes_up": "Upload"})
        peak = ts[["Download", "Upload"]].max()
        left, right = st.columns([3, 2])
        with left:
            fig = px.area(ts, x="time", y=["Download", "Upload"],
                          color_discrete_map={"Download": ui.GREEN, "Upload": ui.PURPLE})
            fig.update_layout(hovermode="x unified")
            fig.update_traces(hovertemplate=f"%{{y:.2f}} {unit}")
            ui.card("How fast is data moving?", fig, "lt_throughput", 330, True,
                    f"peak ↓ {peak['Download']:.2f} · ↑ {peak['Upload']:.2f} {unit}",
                    how=f"Average speed in {unit} for every {b} seconds. Green is download; charcoal is upload.")
        with right.container(border=True, key="nwcard_lt_protocols"):
            ui.question("Which kinds of traffic carry the most data?",
                        "HTTPS and QUIC are encrypted web traffic; HTTP is not encrypted.")
            svc = (df.groupby("service").agg(total=("total", "sum"),
                                             conns=("dst_ip", "nunique")).sort_values("total", ascending=False))
            ranked("Protocol", [(name, r.total, f"{ui.pct(r.total, total_bytes):.0f}% · {r.conns} server{'s' if r.conns != 1 else ''}")
                                for name, r in svc.head(7).iterrows()], ui.BLUE, "lt_proto")

        left, right = st.columns([3, 2])
        with left.container(border=True, key="nwcard_lt_hosts"):
            ui.question("Which servers is this laptop talking to most?",
                        "Speed now = last 30 seconds. Orange tag = known tracker, with its category.")
            hosts = (df.groupby("dest").agg(
                ip=("dst_ip", "first"), cc=("country_code", "first"), city=("city", "first"),
                country=("country", "first"), apps=("process", lambda s: ", ".join(sorted(set(s))[:2])),
                total=("total", "sum"), cat=("category", "first"), trk=("is_tracker", "max"),
                known=("tracker_known", "max")).sort_values("total", ascending=False).head(10))
            rnow = recent.groupby("dest")[["bytes_down", "bytes_up"]].sum() / RATE_S
            rows = []
            for dest, h in hosts.iterrows():
                place = h["city"] if isinstance(h["city"], str) else (h["country"] if isinstance(h["country"], str)
                                                                      else "not located yet")
                down_now = rnow["bytes_down"].get(dest, 0)
                up_now = rnow["bytes_up"].get(dest, 0)
                speed = (f"<span style='color:{ui.GREEN};white-space:nowrap'>↓ {ui.rate(down_now)}</span><br>"
                         f"<span style='color:{ui.PURPLE};white-space:nowrap'>↑ {ui.rate(up_now)}</span>"
                         if down_now + up_now > 0 else f"<span style='color:{ui.MUTED}'>quiet</span>")
                rows.append([f"<b>{ui.esc(dest)}</b><br><span style='color:{ui.MUTED};font-size:.75rem'>"
                             f"{ui.esc(h['ip'])}</span>",
                             f"{ui.flag(h['cc'])} {ui.esc(place)}", ui.esc(h["apps"]), speed,
                             f"<b style='white-space:nowrap'>{human(h['total'])}</b>", tracker_label(h["cat"], h["trk"], h["known"])])
            ui.table(["Host", "Location", "Application", "Speed now", "Total", "Tracker"], rows)
        with right.container(border=True, key="nwcard_lt_apps"):
            ui.question("Which applications use the most data?",
                        "Bar length is data in this window; the grey line shows its share and connections.")
            apps_rank = (df.groupby("process").agg(total=("total", "sum"))
                         .join(df[conn_cols].drop_duplicates().groupby("process").size().rename("conns"))
                         .sort_values("total", ascending=False))
            ranked("Application", [(name, r.total, f"{ui.pct(r.total, total_bytes):.0f}% · {r.conns} connection{'s' if r.conns != 1 else ''}")
                                   for name, r in apps_rank.head(8).iterrows()], ui.TEAL, "lt_apprank")

        with st.container(border=True, key="nwcard_lt_tree"):
            render_traffic_explorer(df)

    with tab_apps:
        apps = (df.groupby("process")
                .agg(upload=("bytes_up", "sum"), download=("bytes_down", "sum"), total=("total", "sum"),
                     tracker_bytes=("tracker_bytes", "sum"), destinations=("dst_ip", "nunique"),
                     flows=("dst_ip", "count"))
                .reset_index().sort_values("total", ascending=False))
        t0, t1, bins = df["window_start"].min(), df["window_start"].max(), 24
        step = max((t1 - t0) / bins, 1)
        tmp = df.assign(_bin=((df["window_start"] - t0) / step).astype(int).clip(upper=bins - 1))
        pivot = (tmp.pivot_table(index="process", columns="_bin", values="total", aggfunc="sum", fill_value=0)
                 .reindex(columns=range(bins), fill_value=0))
        table = pd.DataFrame({
            "Application": apps["process"], "Traffic trend": apps["process"].map(lambda p: pivot.loc[p].tolist()),
            "Download (KB)": apps["download"] / 1024, "Upload (KB)": apps["upload"] / 1024,
            "Destinations": apps["destinations"], "Flow records": apps["flows"],
            "Known tracker traffic (KB)": apps["tracker_bytes"] / 1024})
        st.dataframe(table, hide_index=True, height=440, column_config={
            "Traffic trend": st.column_config.LineChartColumn("Traffic trend", y_min=0),
            "Download (KB)": st.column_config.ProgressColumn(
                format="%.1f", min_value=0, max_value=float(max(table["Download (KB)"].max(), 1))),
            "Upload (KB)": st.column_config.ProgressColumn(
                format="%.1f", min_value=0, max_value=float(max(table["Upload (KB)"].max(), 1))),
            "Known tracker traffic (KB)": st.column_config.NumberColumn(format="%.1f")})
        st.caption("'unknown' means the capture could not match a flow to a process. It does not mean the "
                   "traffic is malicious.")

        top = (df.groupby(["process", "dest", "dst_ip"])
               .agg(upload=("bytes_up", "sum"), download=("bytes_down", "sum"), total=("total", "sum"),
                    country=("country", "first"), city=("city", "first"), isp=("isp", "first"))
               .reset_index().sort_values("total", ascending=False).head(30))
        for col in ("upload", "download", "total"):
            top[col] = top[col].map(human)
        st.markdown("**Top application destinations**")
        st.dataframe(top.rename(columns={"process": "Application", "dest": "Destination", "dst_ip": "Remote IP",
                                         "country": "Country", "city": "City", "isp": "ISP", "upload": "Upload",
                                         "download": "Download", "total": "Total"}), hide_index=True)

    with tab_dest:
        q = st.text_input("Search by domain, IP, country, ISP or application", key="lt_search")
        dests = (df.groupby("dst_ip", dropna=False)
                 .agg(Destination=("dest", "first"), Country=("country", "first"), City=("city", "first"),
                      ISP=("isp", "first"),
                      Applications=("process", lambda s: ", ".join(sorted(set(s.astype(str)))[:5])),
                      upload=("bytes_up", "sum"), download=("bytes_down", "sum"), total=("total", "sum"),
                      tracker=("is_tracker", "max"), known=("tracker_known", "max"))
                 .reset_index().rename(columns={"dst_ip": "IP"}).sort_values("total", ascending=False))
        if q:
            mask = pd.Series(False, index=dests.index)
            for col in ("Destination", "IP", "Country", "City", "ISP", "Applications"):
                mask |= dests[col].fillna("").astype(str).str.contains(q, case=False, regex=False)
            dests = dests[mask]
        dests["Classification"] = np.select(
            [dests["known"] & (dests["tracker"] == 1), dests["known"] & (dests["tracker"] == 0)],
            ["Known tracker", "Not identified as a known tracker"], default="Unclassified")
        for col, name in (("upload", "Upload"), ("download", "Download"), ("total", "Total")):
            dests[name] = dests[col].map(human)
        st.dataframe(dests[["Destination", "IP", "Country", "City", "ISP", "Applications", "Upload", "Download",
                            "Total", "Classification"]].head(500), hide_index=True, height=480)
        st.download_button("Download captured flows as CSV", data=df.to_csv(index=False).encode("utf-8"),
                           file_name="netwatch_flows.csv", mime="text/csv", key="lt_csv")
        st.caption("Locations and ISP details are approximate IP-enrichment results. Private and reserved "
                   "addresses have no public location.")

    ui.footer()


with st.sidebar:
    st.header("Traffic filters")
    options = sorted(set(app_choices()) | set(st.session_state.get("lt_apps", [])))
    st.multiselect("Applications (empty = all)", options, key="lt_apps", placeholder="All applications")
    st.toggle("Include unattributed traffic", value=True, key="lt_unknown")
    st.toggle("Known trackers only", value=False, key="lt_trackers")
    st.toggle("Hide bulk downloads", value=False, key="lt_hide_bulk", help=ui.term("Bulk download"))
    if st.session_state.get("lt_hide_bulk"):
        st.slider("Bulk means more than (MB)", 10, 1000, 50, step=10, key="lt_bulk_mb",
                  help="An application-server pair that moved more than this is hidden.")
    live = st.toggle("Live refresh", value=True, key="lt_live")
    st.divider()
    st.caption("NetLens shows traffic observed by the local packet-capture backend. It never generates "
               "simulated connections.")

ui.hero("Live Traffic", "What is this laptop communicating with? Real network flows captured from this machine.")
range_labels = {
    "1 min": "1m",
    "5 min": "5m",
    "15 min": "15m",
    "30 min": "30m",
    "1 hour": "1h",
}
controls, unit = st.columns([3, 1])
with controls:
    lt_window = st.session_state.get("lt_window", "5 min")
    if lt_window not in WINDOWS:
        lt_window = "5 min"
    st.radio(
        "Time range",
        options=list(WINDOWS),
        index=list(WINDOWS).index(lt_window),
        horizontal=True,
        key="lt_window",
        format_func=lambda value: range_labels[value],
        label_visibility="collapsed",
    )
with unit:
    ui.unit_toggle()
st.fragment(live_view, run_every=REFRESH_SECONDS if live else None)()