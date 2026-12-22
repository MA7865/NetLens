"""Page 2 - World Map. Arcs from this laptop to every destination it talked to. Real captured flows only."""
import math
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import store  # noqa: E402
import ui  # noqa: E402

try:
    import enrich  # noqa: E402
except Exception:          # the map must still work if enrichment cannot be imported
    enrich = None

ui.setup("Map")

# Used only until the backend has looked up this laptop's own location.
FALLBACK_HOME = {"name": "Your laptop", "lat": 33.6844, "lon": 73.0479}
WINDOWS = {"1 min": 60, "5 min": 300, "15 min": 900, "1 hour": 3600}
REPLAY_HOURS = 3
NORMAL, TRACKER = ui.BLUE, ui.ORANGE
LOCAL_TZ = datetime.now().astimezone().tzinfo
human = ui.human


def home():
    loc = enrich.home_location() if enrich else None
    if loc:
        return {"name": f"Your laptop ({loc.get('city') or loc.get('country') or 'approx.'})",
                "lat": float(loc["lat"]), "lon": float(loc["lon"]), "cc": loc.get("country_code"),
                "country": loc.get("country")}
    cc = enrich.home_country() if enrich else None
    return {**FALLBACK_HOME, "cc": cc, "country": None}


def km(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def prepare(df):
    for col in ("bytes_up", "bytes_down", "window_start", "lat", "lon"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["bytes_up"] = df["bytes_up"].fillna(0)
    df["bytes_down"] = df["bytes_down"].fillna(0)
    df["tracker_known"] = df["is_tracker"].notna()
    df["is_tracker"] = pd.to_numeric(df["is_tracker"], errors="coerce").fillna(0)
    df["total"] = df["bytes_up"] + df["bytes_down"]
    dest = df["domain"].fillna("").astype(str).str.strip()
    df["dest"] = dest.where(~dest.isin(["", "nan", "None"]), df["dst_ip"].astype(str))
    df["process"] = df["process"].fillna("unknown").astype(str)
    df["service"] = (df["proto"].fillna("?").astype(str).str.lower() + ":"
                     + pd.to_numeric(df["dst_port"], errors="coerce").fillna(0).astype(int).astype(str))
    df["located"] = df["lat"].notna() & df["lon"].notna()
    if st.session_state.get("map_trackers"):
        df = df[df["is_tracker"] > 0]
    return df


def destinations(df):
    """One row per destination IP that has a location."""
    d = df[df["located"]]
    if d.empty:
        return d
    main_service = (d.groupby(["dst_ip", "service"])["total"].sum().reset_index()
                    .sort_values("total", ascending=False).drop_duplicates("dst_ip").set_index("dst_ip")["service"])
    geo = (d.groupby("dst_ip")
           .agg(dest=("dest", "first"), lat=("lat", "first"), lon=("lon", "first"), city=("city", "first"),
                country=("country", "first"), cc=("country_code", "first"), org=("org", "first"),
                total=("total", "sum"), tracker=("is_tracker", "max"), category=("category", "first"),
                apps=("process", lambda s: ", ".join(sorted(set(s))[:3])))
           .reset_index())
    geo["service"] = geo["dst_ip"].map(main_service)
    geo = geo[geo["total"] >= st.session_state.get("map_min_kb", 0) * 1024]
    return geo.sort_values("total", ascending=False)


def build_map(geo, origin, globe):
    fig = go.Figure()
    biggest = max(float(geo["total"].max()), 1.0)
    weight = np.sqrt(geo["total"] / biggest)          # 0..1, square root so small flows stay visible

    if st.session_state.get("map_arcs", True):
        # Plotly draws one width per trace, so arcs are grouped into four thickness bands.
        bands = [(0.0, 0.25, 1.0), (0.25, 0.5, 2.0), (0.5, 0.75, 3.2), (0.75, 1.01, 4.6)]
        for is_tr, color in ((False, NORMAL), (True, TRACKER)):
            for lo, hi, width in bands:
                part = geo[((geo["tracker"] > 0) == is_tr) & (weight >= lo) & (weight < hi)]
                if part.empty:
                    continue
                lons, lats = [], []
                for la, lo_ in zip(part["lat"], part["lon"]):
                    lons += [origin["lon"], lo_, None]
                    lats += [origin["lat"], la, None]
                fig.add_trace(go.Scattergeo(lon=lons, lat=lats, mode="lines", hoverinfo="skip", showlegend=False,
                                            line=dict(width=width, color=color), opacity=0.75))

    for is_tr, color, name in ((False, NORMAL, "Normal"), (True, TRACKER, "Known tracker")):
        part = geo[(geo["tracker"] > 0) == is_tr]
        if part.empty:
            continue
        size = (6 + 22 * np.sqrt(part["total"] / biggest)).to_numpy()
        hover = [f"<b>{ui.esc(r.dest)}</b><br>{ui.esc(r.org or '')}<br>{ui.esc(r.city or '')}, "
                 f"{ui.esc(r.country or '')}<br>Apps: {ui.esc(r.apps)}<br>{r.service} · {human(r.total)}"
                 + (f"<br><b>Tracker: {ui.esc(r.category)}</b>" if r.tracker else "")
                 for r in part.fillna("").itertuples()]
        fig.add_trace(go.Scattergeo(lon=part["lon"].tolist(), lat=part["lat"].tolist(), mode="markers",
                                    name=name, hovertext=hover, hoverinfo="text",
                                    marker=dict(size=size.tolist(), color=color, opacity=0.9,
                                                line=dict(width=1, color="#FAF8F3"))))

    # Labels on the five biggest locations, like "tcp:443 · 12 MB". Servers that share a city
    # share one position, so each position is labelled once (with its biggest destination).
    top = geo.assign(_pos=geo["lat"].round(1).astype(str) + "," + geo["lon"].round(1).astype(str))
    top = top.drop_duplicates("_pos").head(5)
    fig.add_trace(go.Scattergeo(lon=top["lon"].tolist(), lat=top["lat"].tolist(), mode="text", hoverinfo="skip",
                                showlegend=False, textposition="middle right",
                                text=[f"   {r.service} · {human(r.total)}" for r in top.itertuples()],
                                textfont=dict(color="#1F1E1B", size=11)))

    fig.add_trace(go.Scattergeo(lon=[origin["lon"]], lat=[origin["lat"]], mode="markers+text", name="Your laptop",
                                text=[origin["name"]], textposition="bottom center", hoverinfo="text",
                                textfont=dict(color="#1F1E1B"),
                                marker=dict(size=14, color="#1F1E1B", line=dict(width=3, color="#FAF8F3"))))

    geo_style = dict(showcountries=True, countrycolor="#D3CFC3", coastlinecolor="#C5C1B6", showland=True,
                     landcolor="#FAF8F3", showocean=True, oceancolor="#E8E4D9", showframe=False,
                     bgcolor="rgba(0,0,0,0)", showlakes=False)
    if globe:
        fig.update_geos(projection_type="orthographic",
                        projection_rotation=dict(lon=origin["lon"], lat=max(min(origin["lat"], 60), -60)),
                        lataxis=dict(showgrid=True, gridcolor="#D8D4C8"), lonaxis=dict(showgrid=True,
                                                                                       gridcolor="#D8D4C8"),
                        **geo_style)
    else:
        fig.update_geos(projection_type="natural earth", **geo_style)
    fig.update_layout(height=600 if globe else 560, margin=dict(l=0, r=0, t=0, b=0),
                      paper_bgcolor="rgba(0,0,0,0)", font=dict(color="#1F1E1B"),
                      legend=dict(orientation="h", y=0.02, x=0.01, bgcolor="rgba(0,0,0,0)"),
                      hoverlabel=dict(
                          bgcolor="#FAF8F3",
                          bordercolor="#DCD8CC",
                          font=dict(color="#1F1E1B", family="JetBrains Mono, Consolas, monospace", size=12),
                          align="left",
                          namelength=-1,
                      ))
    return fig


def insights(geo, df, origin, window_text):
    lines = []
    total = geo["total"].sum()
    if total <= 0:
        return lines
    countries = geo.groupby("country").agg(total=("total", "sum"), city=("city", "first"))
    countries = countries.sort_values("total", ascending=False)
    top_country = countries.index[0]
    lines.append(f"Your data reached <b>{len(countries)} {'country' if len(countries) == 1 else 'countries'}</b> "
                 f"{window_text}. The most went to <b>{ui.esc(top_country)}</b>: {human(countries.iloc[0]['total'])} "
                 f"({ui.pct(countries.iloc[0]['total'], total):.0f}%).")
    if origin.get("cc"):
        dom = geo.loc[geo["cc"].astype(str).str.upper() == str(origin["cc"]).upper(), "total"].sum()
        name = origin.get("country") or origin["cc"]
        lines.append(f"{ui.pct(dom, total):.0f}% stayed in {ui.esc(name)}; "
                     f"{100 - ui.pct(dom, total):.0f}% went abroad.")
    trk = geo[geo["tracker"] > 0]
    if not trk.empty:
        lines.append(f"<b>{len(trk)} tracker server{'s' if len(trk) != 1 else ''}</b> received data, in "
                     f"{trk['country'].nunique()} countr{'ies' if trk['country'].nunique() != 1 else 'y'} "
                     f"(mostly {ui.esc(trk.groupby('country')['total'].sum().idxmax())}).")
    elif df["tracker_known"].any():
        lines.append("No known tracker servers on the map in this window.")
    far = geo.assign(dist=[km(origin["lat"], origin["lon"], a, b) for a, b in zip(geo["lat"], geo["lon"])])
    f = far.sort_values("dist", ascending=False).iloc[0]
    if f["dist"] > 50:
        place = f["city"] if isinstance(f["city"], str) else f["country"]
        lines.append(f"The farthest server was <b>{ui.esc(f['dest'])}</b> in {ui.esc(place)}, about "
                     f"{f['dist']:,.0f} km away.")
    unloc = df.loc[~df["located"] & ~df["country"].eq("LAN"), "dst_ip"].nunique()
    if unloc:
        lines.append(f"{unloc} destination{'s are' if unloc != 1 else ' is'} not on the map yet "
                     "(waiting for a location lookup).")
    return lines[:4]


def country_list(geo):
    c = (geo.groupby(["country", "cc"], dropna=False)
         .agg(total=("total", "sum"), servers=("dst_ip", "nunique"), trackers=("tracker", "sum"))
         .reset_index().sort_values("total", ascending=False).head(12))
    if c.empty:
        ui.empty()
        return
    top = c["total"].max() or 1
    rows = []
    for r in c.itertuples():
        trk = (f" · <span style='color:{ui.RED}'>{int(r.trackers)} tracker{'s' if r.trackers != 1 else ''}</span>"
               if r.trackers else "")
        rows.append([f"{ui.flag(r.cc)} {ui.esc(r.country)}",
                     f"{ui.bar(100 * r.total / top, ui.RED if r.trackers else ui.BLUE, wide=True)}"
                     f"<span style='color:{ui.MUTED};font-size:.74rem'>{int(r.servers)} "
                     f"server{'s' if r.servers != 1 else ''}{trk}</span>",
                     f"<b style='white-space:nowrap'>{human(r.total)}</b>"])
    ui.table(["Country", "Share", "Data"], rows)


def latest_connections(df):
    d = (df.groupby(["window_start", "process", "dest"])
         .agg(service=("service", "first"), total=("total", "sum"), cc=("country_code", "first"),
              city=("city", "first"), country=("country", "first"), trk=("is_tracker", "max"),
              cat=("category", "first"), known=("tracker_known", "max"))
         .reset_index().sort_values(["window_start", "total"], ascending=False).head(12))
    if d.empty:
        ui.empty()
        return
    rows = []
    for r in d.itertuples():
        place = r.city if isinstance(r.city, str) else (r.country if isinstance(r.country, str) else "not located yet")
        if r.trk:
            cat = r.cat if r.cat in ui.CATEGORY_COLOR else "Other"
            tag = ui.badge(cat, ui.CATEGORY_COLOR[cat])
        else:
            tag = ui.badge("Unclassified", ui.AMBER) if not r.known else f"<span style='color:{ui.MUTED}'>—</span>"
        rows.append([datetime.fromtimestamp(r.window_start, LOCAL_TZ).strftime("%H:%M:%S"), ui.esc(r.process),
                     f"<b>{ui.esc(r.dest)}</b>", f"{ui.flag(r.cc)} {ui.esc(place)}",
                     f"<code>{ui.esc(r.service)}</code>", human(r.total), tag])
    ui.table(["Time", "Application", "Destination", "Location", "Protocol", "Data", "Tracker"], rows)


def map_view():
    now = time.time()
    replay = st.session_state.get("map_replay", False)
    window_label = st.session_state.get("map_window", "5 min")
    window_s = WINDOWS[window_label]

    if replay:
        end = st.session_state.get("map_replay_at")
        end = float(end) if end else now
        raw = store.get_flows(since_seconds=now - end + 2 * window_s)
        raw = raw[raw["window_start"] <= end] if not raw.empty else raw
        window_text = (f"in the {window_label} up to "
                       f"{datetime.fromtimestamp(end, LOCAL_TZ).strftime('%H:%M')} (replay)")
    else:
        end = now
        raw = store.get_flows(since_seconds=2 * window_s)
        window_text = f"in the last {window_label}"

    if raw.empty:
        ui.status(False)
        st.info("No traffic captured in this period. Start the backend and use the internet for a minute; "
                "the enrichment loop locates each new destination within a few seconds.")
        ui.footer()
        return

    both = prepare(raw)
    df = both[both["window_start"] > end - window_s]
    prev = both[both["window_start"] <= end - window_s]
    geo, geo_prev = destinations(df), destinations(prev)
    if not replay:
        ui.status(now - raw["window_start"].max() < 20)
    else:
        st.markdown(f'<div style="text-align:right;margin-bottom:.6rem">'
                    f'{ui.badge("REPLAY · recorded traffic", ui.AMBER)}</div>', unsafe_allow_html=True)

    if geo.empty:
        ui.insight([], "Key insights")
        ui.empty("No located destinations match the filters yet. Locations appear a few seconds after "
                 "new traffic, once ipwho.is has answered.")
        ui.footer()
        return

    origin = home()
    ui.insight(insights(geo, df, origin, window_text))
    ui.how_to_read(
        "- Every line starts at **your laptop** (charcoal dot) and ends at a server it exchanged data with.\n"
        "- **Thicker lines and bigger dots mean more data.** Orange is a known tracker; charcoal is other traffic.\n"
        "- The five biggest destinations are labelled with their protocol and port (`tcp:443` is HTTPS, "
        "`udp:443` is QUIC) and the data moved.\n"
        "- Switch to **3D globe** in the sidebar and drag it to turn it.\n"
        "- **Replay** steps back through stored traffic from the last few hours; nothing is simulated.\n"
        "- Locations are where the server's IP address is registered, at city level. Large companies "
        "often show up in the USA even when the server is closer.")

    period = f"previous {window_label}"
    trk_now = geo[geo["tracker"] > 0]
    intl = None
    if origin.get("cc"):
        dom = geo.loc[geo["cc"].astype(str).str.upper() == str(origin["cc"]).upper(), "total"].sum()
        intl = 100 - ui.pct(dom, geo["total"].sum())
    unloc = df.loc[~df["located"] & ~df["country"].eq("LAN"), "dst_ip"].nunique()
    ui.kpi_row([
        dict(title="Destinations on the map", value=f"{len(geo):,}", color=ui.BLUE,
             note=f"{unloc} waiting for a location" if unloc else "all located",
             delta=ui.delta(len(geo), len(geo_prev), period)),
        dict(title="Countries", value=f"{geo['country'].nunique():,}", color=ui.TEAL, note="reached by your data",
             delta=ui.delta(geo["country"].nunique(), geo_prev["country"].nunique() if not geo_prev.empty else 0,
                            period)),
        dict(title="Sent abroad", value=None if intl is None else f"{intl:.0f}%", color=ui.PURPLE,
             note="share of data leaving your country" if intl is not None else "waiting for your country",
             help="Data to servers outside the country of this laptop's public IP address."),
        dict(title="Tracker servers", value=f"{len(trk_now):,}", color=ui.RED,
             note=(f"{human(trk_now['total'].sum())} exchanged" if len(trk_now) else "none detected"),
             delta=ui.delta(len(trk_now), int((geo_prev["tracker"] > 0).sum()) if not geo_prev.empty else 0,
                            period, higher_is_bad=True),
             help=ui.term("Tracker")),
        dict(title="Data mapped", value=human(geo["total"].sum()), color=ui.GREEN,
             note=f"{ui.pct(geo['total'].sum(), df['total'].sum()):.0f}% of captured traffic",
             delta=ui.delta(geo["total"].sum(), geo_prev["total"].sum() if not geo_prev.empty else 0, period)),
    ])

    globe = st.session_state.get("map_view", "2D map") == "3D globe"
    left, right = st.columns([3, 1])
    with left.container(border=True, key="nwcard_map_world"):
        ui.question("Where in the world is my data going?",
                    "Thicker lines carry more data. Hover a dot for the server, owner and applications.")
        st.plotly_chart(build_map(geo, origin, globe), key="map_world")
    with right.container(border=True, key="nwcard_map_countries"):
        ui.question("Which countries receive the most?", "Orange bars contain at least one tracker.")
        country_list(geo)

    with st.container(border=True, key="nwcard_map_latest"):
        ui.question("Latest connections", "Newest first. Each row is one application talking to one server "
                                         "in a 5-second window.")
        latest_connections(df)

    with st.container(border=True, key="nwcard_map_table"):
        st.markdown("**All mapped destinations**")
        st.dataframe(pd.DataFrame({
            "Domain": geo["dest"], "IP": geo["dst_ip"], "Organisation": geo["org"], "City": geo["city"],
            "Country": geo["country"], "Apps": geo["apps"], "Protocol": geo["service"],
            "Data": geo["total"].map(human),
            "Tracker": np.where(geo["tracker"] > 0, geo["category"].fillna("Tracker"), ""),
        }), hide_index=True, height=320)

    ui.footer()


with st.sidebar:
    st.header("Map filters")
    st.radio("View", ["2D map", "3D globe"], horizontal=True, key="map_view")
    st.slider("Hide destinations below (KB)", 0, 500, 0, key="map_min_kb")
    st.toggle("Trackers only", key="map_trackers")
    st.toggle("Draw arcs", value=True, key="map_arcs")
    st.divider()
    replay = st.toggle("Replay history", value=False, key="map_replay",
                       help=f"Step back through stored real traffic from the last {REPLAY_HOURS} hours.")
    if replay:
        first = store.get_flows(since_seconds=REPLAY_HOURS * 3600)
        if first.empty:
            st.caption("No stored traffic to replay yet.")
        else:
            # Whole minutes, so the options stay the same between refreshes.
            t0 = int(first["window_start"].min() // 60 * 60)
            t1 = int(time.time() // 60 * 60 + 60)
            steps = list(range(t0, t1 + 1, 60))
            if st.session_state.get("map_replay_at") not in steps:
                st.session_state["map_replay_at"] = steps[-1]
            st.select_slider("Show traffic up to", options=steps, key="map_replay_at",
                             format_func=lambda t: datetime.fromtimestamp(t, LOCAL_TZ).strftime("%H:%M"))
            st.caption("Uses the window above, ending at the chosen minute.")
    live = st.toggle("Live refresh", value=True, key="map_live", disabled=replay,
                     help="Paused while replaying history.")

ui.hero("World Map", "Every line starts at your laptop and ends at a server it talked to. Orange marks known trackers.")
range_labels = {
    "1 min": "1m",
    "5 min": "5m",
    "15 min": "15m",
    "1 hour": "1h",
}
controls, _ = st.columns([3, 1])
with controls:
    map_window = st.session_state.get("map_window", "5 min")
    if map_window not in WINDOWS:
        map_window = "5 min"
    st.radio(
        "Time range",
        options=list(WINDOWS),
        index=list(WINDOWS).index(map_window),
        horizontal=True,
        key="map_window",
        format_func=lambda value: range_labels[value],
        label_visibility="collapsed",
    )
st.fragment(map_view, run_every=5 if (live and not replay) else None)()
