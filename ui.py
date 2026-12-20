"""ui.py - NetWatch design system: colours, CSS, KPI cards, pills, tables, chart style."""
import base64
import html
import time
from pathlib import Path

import pandas as pd
import streamlit as st

CARD, BORDER, MUTED = "#FFFFFF", "#E2E8F0", "#64748B"
BLUE, GREEN, TEAL, PURPLE = "#0F172A", "#16A34A", "#334155", "#64748B"
ORANGE, RED, AMBER = "#D97706", "#DC2626", "#D97706"
GREEN_TEXT, AMBER_TEXT, RED_TEXT = "#15803D", "#B45309", "#B91C1C"
SEVERITY = {"high": RED, "warn": AMBER, "info": BLUE}
GRADE = {"A": GREEN, "B": TEAL, "C": AMBER, "D": ORANGE, "F": RED}
PALETTE = ["#0F172A", "#334155", "#475569", "#64748B", "#94A3B8",
           "#A8B3C2", "#CBD5E1", "#D7DEE8", "#E2E8F0"]

_CSS = """<style>
:root { /*THEME*/ --nw-ink:#0F172A; --nw-muted:#64748B; --nw-hairline:#E2E8F0;
  --nw-page:#F8FAFC; --nw-surface:#FFFFFF; --nw-hover:#F1F5F9;
  --nw-input:#FFFFFF; --nw-input-border:#CBD5E1; --nw-tooltip:#FFFFFF; --nw-logo-filter:none; }
html, body, .stApp, [data-testid="stAppViewContainer"] {background:var(--nw-page); color:var(--nw-ink);}
.stApp, [data-testid="stMarkdownContainer"], [data-testid="stWidgetLabel"] {
  color:var(--nw-ink); font-family:Inter,"Segoe UI",system-ui,sans-serif;}
#MainMenu, footer, [data-testid="stDeployButton"] {visibility:hidden;}
header[data-testid="stHeader"] {background:transparent; height:2.5rem;}
header[data-testid="stHeader"] [data-testid="stToolbar"] {visibility:hidden; height:0;}
header[data-testid="stHeader"] button[data-testid="collapsedControl"] {visibility:visible;}
.block-container {padding:2rem 2.2rem 3rem; max-width:1500px;}
section[data-testid="stSidebar"] {background:var(--nw-surface); border-right:1px solid var(--nw-hairline);}
section[data-testid="stSidebar"] > div {background:var(--nw-surface);}
section[data-testid="stSidebar"] img {filter:var(--nw-logo-filter);}
[data-testid="stSidebarNav"] a {border-radius:2px; padding:.48rem .7rem; margin:2px 0; color:var(--nw-muted);}
[data-testid="stSidebarNav"] a[aria-current="page"] {background:transparent; color:var(--nw-ink);
  border-left:2px solid var(--nw-ink); font-weight:650;}
h1 a, h2 a, h3 a, h4 a {display:none !important;}
div[data-testid="stVerticalBlockBorderWrapper"], div[class*="st-key-nwcard"] {
  background:var(--nw-surface); border:1px solid var(--nw-hairline) !important;
  border-radius:2px !important; box-shadow:none !important;
}
div[data-testid="stVerticalBlockBorderWrapper"] {padding:.7rem .8rem;}
div[data-testid="stTabs"] button[aria-selected="true"] {color:var(--nw-ink);}
.nw-hero h1 {font-size:1.75rem; font-weight:650; margin:0; padding:0; color:var(--nw-ink);}
.nw-hero .sub {color:var(--nw-muted); font-size:.9rem; margin:4px 0 .5rem;}
.nw-page-header {display:flex; align-items:flex-end; justify-content:space-between; gap:1.5rem;
  border-bottom:1px solid var(--nw-hairline); padding:1.4rem 0 1rem; margin:0 0 1.5rem;}
.nw-header-title {padding:1.4rem 0 1rem;}
div[data-testid="stHorizontalBlock"]:has(.nw-header-title) {
  align-items:flex-end; border-bottom:1px solid var(--nw-hairline); margin-bottom:1.5rem;}
.nw-page-title {font-size:1.75rem; line-height:1.2; font-weight:650; color:var(--nw-ink);}
.nw-page-subtitle {font-size:.9rem; color:var(--nw-muted); margin-top:.3rem;}
.nw-page-controls {display:flex; align-items:center; justify-content:flex-end; gap:.5rem;}
.nw-pill {display:inline-block; padding:2px 6px; border-radius:2px; font-size:.68rem;
  font-weight:650; border:1px solid var(--nw-hairline); font-family:"JetBrains Mono","Cascadia Mono",Consolas,monospace;}
.nw-section-title {display:flex; align-items:center; gap:.65rem; margin:2rem 0 .55rem;
  color:var(--nw-muted); font-size:.72rem; font-weight:650; letter-spacing:.12em; text-transform:uppercase;}
.nw-section-title:after {content:""; height:1px; background:var(--nw-hairline); flex:1;}
.nw-brand {display:flex; align-items:center; gap:.55rem; padding:.4rem 0 .9rem;
  color:var(--nw-ink); font-size:1.05rem; font-weight:650; border-bottom:1px solid var(--nw-hairline);}
.nw-brand svg {width:26px; height:26px; flex:none;}
.nw-sidebar-status {margin:.3rem 0; color:var(--nw-muted); font-size:.72rem; letter-spacing:.05em;}
.nw-sidebar-status .dot {font-size:.9rem; margin-right:.35rem;}
.nw-sidebar-footer {color:var(--nw-muted); font-size:.68rem; margin-top:.3rem;}
.nw-mono {font-family:"JetBrains Mono","Cascadia Mono",Consolas,monospace;
  font-variant-numeric:tabular-nums; white-space:nowrap;}
.nw-kpi {background:var(--nw-surface); border:0; border-radius:0; padding:10px 14px; height:100%;}
.nw-kpi .t {font-size:.72rem; letter-spacing:.04em; color:var(--nw-muted); text-transform:uppercase;}
.nw-kpi .v {font-family:"JetBrains Mono","Cascadia Mono",Consolas,monospace;
  font-variant-numeric:tabular-nums; font-size:1.65rem; font-weight:650; line-height:1.25;
  color:var(--nw-ink);}
.nw-kpi .d {font-size:.74rem; margin-bottom:4px; color:var(--nw-muted);}
div[data-testid="stHorizontalBlock"]:has(.nw-kpi) :is([data-testid="stColumn"], [data-testid="column"]) {
  border-right:1px solid var(--nw-hairline);}
div[data-testid="stHorizontalBlock"]:has(.nw-kpi) :is([data-testid="stColumn"], [data-testid="column"]):last-child {
  border-right:0;}
.nw-badge {display:inline-block; padding:2px 6px; border-radius:2px; font-size:.68rem;
  font-weight:650; letter-spacing:.04em; font-family:"JetBrains Mono","Cascadia Mono",Consolas,monospace;}
.nw-table {width:100%; border-collapse:collapse; font-size:.82rem;}
.nw-table-wrap {max-height:70vh; overflow:auto; border:0;}
.nw-table thead {position:sticky; top:0; z-index:1; background:var(--nw-surface);}
.nw-table th {text-align:left; color:var(--nw-muted); font-weight:650; font-size:.68rem;
  text-transform:uppercase; letter-spacing:.08em; padding:7px 9px; border-bottom:1px solid var(--nw-hairline);}
.nw-table td {padding:6px 9px; border-bottom:1px solid var(--nw-hairline); vertical-align:middle; line-height:1.35;}
.nw-table tr:hover td {background:var(--nw-hover);}
.nw-risk {display:inline-flex; align-items:center; justify-content:center; width:24px; height:24px;
  border-radius:2px; font-size:.72rem; font-weight:650; line-height:1;
  font-family:"JetBrains Mono","Cascadia Mono",Consolas,monospace; font-variant-numeric:tabular-nums;}
.nw-bar {display:inline-block; width:110px; height:7px; background:var(--nw-hover);
  border-radius:1px; vertical-align:middle; overflow:hidden; margin-right:8px;}
.nw-bar.wide {display:block; width:100%; margin:0;}
.nw-bar > div {height:100%; border-radius:0;}
.nw-tip {color:var(--nw-muted); cursor:help; font-size:.8rem;}
.nw-delta {font-family:"JetBrains Mono","Cascadia Mono",Consolas,monospace;
  font-variant-numeric:tabular-nums; font-size:.7rem; color:var(--nw-muted); margin-bottom:4px;}
.nw-how {color:var(--nw-muted); font-size:.78rem; margin:-4px 0 6px;}
.nw-insight {background:var(--nw-surface); border:1px solid var(--nw-hairline);
  border-left:3px solid var(--nw-ink); border-radius:2px; padding:12px 16px; margin:0 0 1rem;}
.nw-insight .h {font-weight:650; font-size:.72rem; letter-spacing:.1em;
  color:var(--nw-muted); text-transform:uppercase; margin-bottom:4px;}
.nw-insight ul {margin:0; padding-left:1.1rem;}
.nw-insight li {margin:3px 0; font-size:.9rem;}
.nw-empty {color:var(--nw-muted); font-size:.84rem; padding:13px 12px;
  border:1px solid var(--nw-hairline); border-radius:2px; min-height:46px;}
.nw-footer {color:var(--nw-muted); font-size:.72rem; border-top:1px solid var(--nw-hairline);
  margin-top:2rem; padding-top:.7rem;}
.nw-legend span {display:inline-block; margin-right:14px; font-size:.78rem;}
.nw-legend i {display:inline-block; width:8px; height:8px; border-radius:0; margin-right:5px;}
.nw-section-title, .nw-page-title, .nw-kpi .v {font-variant-numeric:tabular-nums;}
input, textarea, [data-baseweb="select"] > div {border-radius:2px !important;}
button, [data-testid="stDownloadButton"] button {border-radius:2px !important;}
[data-testid="stRadio"] [role="radiogroup"] {gap:0 !important;}
[data-testid="stRadio"] [role="radiogroup"] label {
  min-height:32px; border:1px solid var(--nw-input-border); border-radius:2px !important;
  padding:4px 8px; margin-right:-1px; background:var(--nw-input); color:var(--nw-ink);}
[data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {
  background:var(--nw-ink); color:var(--nw-surface);}
button:focus-visible, input:focus-visible, textarea:focus-visible, [tabindex]:focus-visible {
  outline:2px solid var(--nw-ink) !important; outline-offset:2px;}
[data-testid="stTextInput"] input, [data-testid="stNumberInput"] input,
[data-testid="stSelectbox"] [data-baseweb="select"] > div {
  background:var(--nw-input); color:var(--nw-ink); border-color:var(--nw-input-border);}
[data-testid="stExpander"], [data-testid="stDataFrame"], [data-testid="stTable"] {
  border:1px solid var(--nw-hairline); border-radius:2px;}
[data-testid="stDataFrame"] {font-family:"JetBrains Mono","Cascadia Mono",Consolas,monospace;
  font-variant-numeric:tabular-nums;}
.nw-table td:has(> .nw-mono), .nw-table th:has(> .nw-mono) {text-align:right;}
[data-testid="stCaptionContainer"], .stCaption {color:var(--nw-muted);}
@media (max-width:1000px) {
  .block-container {padding:1.4rem 1rem 2rem;}
  div[data-testid="stHorizontalBlock"] {flex-wrap:wrap !important; gap:.55rem;}
  div[data-testid="stHorizontalBlock"] > :is([data-testid="stColumn"], [data-testid="column"]) {
    flex:1 1 calc(50% - .55rem) !important; min-width:0;}
  div[data-testid="stHorizontalBlock"]:has(.st-key-nwcard_alerts_overall_privacy) >
    :is([data-testid="stColumn"], [data-testid="column"]) {flex:1 1 100% !important;}
  .nw-kpi .v {font-size:1.25rem;}
  .nw-page-header {align-items:flex-start; flex-direction:column;}
  .nw-page-controls {justify-content:flex-start; flex-wrap:wrap; width:100%;}
}
@media (max-width:600px) {
  div[data-testid="stHorizontalBlock"] > :is([data-testid="stColumn"], [data-testid="column"]) {
    flex:1 1 100% !important;}
  .nw-page-title {font-size:1.5rem;}
}
</style>"""


def _theme_css():
    """Return light or dark CSS variables for custom elements and Streamlit widgets."""
    if str(st.session_state.get("nw_theme", "Light")).lower() == "dark":
        return (
            "--nw-page:#0B1220;--nw-surface:#0F172A;--nw-ink:#E2E8F0;"
            "--nw-muted:#94A3B8;--nw-hairline:#1E293B;--nw-hover:#172033;"
            "--nw-input:#0F172A;--nw-input-border:#334155;--nw-tooltip:#0F172A;"
            "--nw-logo-filter:invert(1);"
        )
    return (
        "--nw-page:#F8FAFC;--nw-surface:#FFFFFF;--nw-ink:#0F172A;"
        "--nw-muted:#64748B;--nw-hairline:#E2E8F0;--nw-hover:#F1F5F9;"
        "--nw-input:#FFFFFF;--nw-input-border:#CBD5E1;--nw-tooltip:#FFFFFF;"
        "--nw-logo-filter:none;"
    )


def _font_faces():
    """Embed optional self-hosted fonts; system fallbacks work when they are unavailable."""
    directory = Path(__file__).resolve().parent / "assets" / "fonts"
    faces = []
    for family, filename in (
        ("Inter", "Inter.woff2"),
        ("JetBrains Mono", "JetBrainsMono.woff2"),
    ):
        path = directory / filename
        if path.is_file():
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            faces.append(
                f'@font-face{{font-family:"{family}";src:url(data:font/woff2;base64,'
                f'{encoded}) format("woff2");font-style:normal;font-weight:100 900;'
                'font-display:swap;}'
            )
    return "".join(faces)


def setup(title):
    """Call first on every page, in place of st.set_page_config."""
    st.set_page_config(page_title=f"NetWatch | {title}", page_icon="assets/logo.svg", layout="wide")
    css = _CSS.replace("/*THEME*/", _theme_css()).replace("</style>", _font_faces() + "</style>")
    st.markdown(css, unsafe_allow_html=True)


def mono(text):
    """Return escaped tabular-monospace text for numeric and network identifiers."""
    return f'<span class="nw-mono">{esc(text)}</span>'


def page_header(title, subtitle, controls=None):
    """Render a compact page title and optional same-row controls."""
    if callable(controls):
        title_col, control_col = st.columns([1.2, 1.8])
        with title_col:
            st.markdown(
                '<div class="nw-header-title"><div class="nw-page-title">'
                f'{esc(title)}</div><div class="nw-page-subtitle">{esc(subtitle)}</div>'
                '</div></div>',
                unsafe_allow_html=True,
            )
        with control_col:
            controls()
    else:
        detail = f'<div class="nw-page-subtitle">{esc(subtitle)}</div>' if subtitle else ""
        st.markdown(
            '<div class="nw-page-header"><div><div class="nw-page-title">'
            f'{esc(title)}</div>{detail}</div></div>',
            unsafe_allow_html=True,
        )


def app_sidebar(store):
    """Render the shared sidebar controls and capture status for the navigation app."""
    with st.sidebar:
        meta = store.get_meta_all()
        running = str(meta.get("capture_running", "")).strip() == "1"
        try:
            last_packet = float(meta.get("last_packet_ts"))
        except (TypeError, ValueError):
            last_packet = None
        fresh = last_packet is not None and time.time() - last_packet < 15
        if running and fresh:
            label, color = "CAPTURING", GREEN
        elif running:
            label, color = "WAITING", AMBER
        elif str(meta.get("capture_running", "")).strip() == "0":
            label, color = "STOPPED", RED
        else:
            label, color = "WAITING", AMBER
        st.markdown(
            f'<div class="nw-sidebar-status"><span class="dot" style="color:{color}">●</span>'
            f'{mono(label)}</div>',
            unsafe_allow_html=True,
        )
        st.radio("Appearance", ("Light", "Dark"), key="nw_theme", horizontal=True)
        st.radio(
            "View detail",
            ("Simple", "Detailed"),
            key="nw_detail",
            horizontal=True,
        )
        st.markdown('<div class="nw-sidebar-footer">LOCAL NETWORK MONITOR</div>',
                    unsafe_allow_html=True)


def toast_new_high_alert(store):
    """Toast once per newly recorded high alert during this Streamlit session."""
    alerts = store.get_alerts(limit=10000)
    if alerts.empty:
        st.session_state.setdefault("nw_last_high_alert_id", 0)
        return
    if "id" not in alerts:
        st.session_state.setdefault("nw_last_high_alert_id", 0)
        return
    ids = pd.to_numeric(alerts["id"], errors="coerce")
    current_max = int(ids.max()) if ids.notna().any() else 0
    previous_id = st.session_state.get("nw_last_high_alert_id")
    if previous_id is None:
        st.session_state["nw_last_high_alert_id"] = current_max
        return
    if "severity" not in alerts:
        return
    severities = alerts["severity"].fillna("").astype(str).str.lower()
    high = alerts.loc[severities.isin(("high", "critical")) & ids.notna()].copy()
    if high.empty:
        st.session_state["nw_last_high_alert_id"] = max(int(previous_id), current_max)
        return
    high["_id"] = pd.to_numeric(high["id"], errors="coerce")
    latest = high.sort_values("_id").iloc[-1]
    latest_id = int(latest["_id"])
    if latest_id > int(previous_id):
        message = latest.get("message")
        st.toast(
            esc(message)
            if message and not pd.isna(message)
            else "A new high-severity alert was recorded."
        )
    st.session_state["nw_last_high_alert_id"] = max(int(previous_id), current_max)


def hero(title, subtitle=""):
    st.markdown(
        f'<div class="nw-hero"><h1>{esc(title)}</h1>'
        f'<div class="sub">{esc(subtitle)}</div></div>',
                unsafe_allow_html=True)


def status(live):
    color, text, ink = (
        (GREEN, "CAPTURING", GREEN_TEXT)
        if live
        else (AMBER, "WAITING", AMBER_TEXT)
    )
    st.markdown(
        f'<div style="text-align:right;margin-bottom:.6rem">'
        f'<span class="nw-badge" style="color:{ink};border:1px solid {color};'
        f'background:transparent"><span style="color:{color}">●</span> '
        f'{mono(text)} · {mono(time.strftime("%H:%M:%S"))}</span></div>',
        unsafe_allow_html=True,
    )


def esc(text):
    return html.escape(str(text))


def human(n):
    n = float(n)
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def spark(values, color, w=120, h=32):
    vals = [float(v) for v in values]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    pts = " ".join(f"{i * w / (len(vals) - 1):.1f},{h - 3 - (v - lo) / span * (h - 6):.1f}"
                   for i, v in enumerate(vals))
    return (f'<svg width="100%" height="{h}" viewBox="0 0 {w} {h}" preserveAspectRatio="none">'
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.5" '
            f'vector-effect="non-scaling-stroke"/></svg>')


def kpi_row(items):
    """
    items: dicts with title and value, and optionally:
        note    plain-English line under the value ("17 applications are active")
        delta   change versus the previous period, from ui.delta(...)
        help    tooltip text shown on the (i) next to the title
        series  values for the sparkline
        color   accent colour
    A value of None shows "n/a" so a card never displays a misleading zero.
    """
    for row_start in range(0, len(items), 4):
        row_items = items[row_start:row_start + 4]
        for col, it in zip(st.columns(len(row_items)), row_items):
            color = it.get("color", BLUE)
            ink = _semantic_text(color)
            value = it.get("value")
            value = "n/a" if value is None else value
            tip = (f' <span class="nw-tip" title="{esc(it["help"])}">ⓘ</span>'
                   if it.get("help") else "")
            col.markdown(
                f'<div class="nw-kpi"><div class="t">{esc(it["title"])}{tip}</div>'
                f'<div class="v">{esc(value)}</div>'
                f'<div class="d" style="color:{ink}">{esc(it.get("note", ""))}</div>'
                f'{it.get("delta", "")}'
                f'{spark(it.get("series", ()), color)}</div>',
                unsafe_allow_html=True,
            )


def _semantic_text(color):
    """Choose a high-contrast text shade for semantic accents."""
    return {
        RED: RED_TEXT,
        AMBER: AMBER_TEXT,
        ORANGE: AMBER_TEXT,
        GREEN: GREEN_TEXT,
        "#94A3B8": "#64748B",
        "#CBD5E1": "#64748B",
    }.get(color, color)


def badge(text, color):
    return (
        f'<span class="nw-badge" style="background:transparent;color:{_semantic_text(color)};'
        f'border:1px solid {color}"><span style="color:{color}">●</span> '
        f'{mono(str(text).upper())}</span>'
    )


def risk_circle(score):
    """Render a 24px square risk cell: grey 1-3, amber 4-6, and solid red 7-10."""
    try:
        numeric = float(score)
        value = int(numeric)
        if numeric != value:
            value = None
    except (TypeError, ValueError, OverflowError):
        value = None
    if value is None or not 1 <= value <= 10:
        return (
            '<span class="nw-risk" title="Risk score unavailable" '
            'style="border:1px solid #94A3B8;color:#64748B">n/a</span>'
        )
    color = "#94A3B8" if value <= 3 else AMBER if value <= 6 else RED
    fill = RED if value >= 7 else "transparent"
    text = "#FFFFFF" if value >= 7 else _semantic_text(color)
    title = esc("Risk score {} of 10".format(value))
    return (
        f'<span class="nw-risk nw-mono" title="{title}" style="border:1px solid {color};'
        f'background:{fill};color:{text}">{esc(value)}</span>'
    )


def bar(pct, color, wide=False):
    pct = max(0.0, min(100.0, float(pct)))
    width = max(pct, 2) if pct > 0 else 0
    return f'<span class="nw-bar{" wide" if wide else ""}"><div style="width:{width}%;background:{color}"></div></span>'


def table(headers, rows):
    """Cells must already be HTML-safe: wrap raw text in ui.esc()."""
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    st.markdown(f'<div class="nw-table-wrap"><table class="nw-table"><thead><tr>{head}</tr></thead>'
                f'<tbody>{body}</tbody></table></div>',
                unsafe_allow_html=True)


def top_other(df, label, value, n=6):
    """Keep the n biggest slices and merge the rest into 'Other' so donuts stay readable."""
    d = df.sort_values(value, ascending=False)
    if len(d) <= n:
        return d
    rest = pd.DataFrame({label: ["Other"], value: [d.iloc[n:][value].sum()]})
    return pd.concat([d.iloc[:n], rest], ignore_index=True)


def style(fig, height=300, legend=False):
    dark = str(st.session_state.get("nw_theme", "Light")).lower() == "dark"
    ink = "#E2E8F0" if dark else "#0F172A"
    muted = "#94A3B8" if dark else "#64748B"
    hairline = "#1E293B" if dark else "#E2E8F0"
    surface = "#0F172A" if dark else "#FFFFFF"
    fig.update_layout(
        height=height,
        margin=dict(l=4, r=8, t=28 if legend else 8, b=4),
        showlegend=legend,
        colorway=PALETTE,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family='Inter,"Segoe UI",system-ui,sans-serif', color=ink, size=12),
        hoverlabel=dict(bgcolor=surface, bordercolor=hairline, font=dict(color=ink)),
        legend=dict(
            orientation="h",
            y=1.02,
            yanchor="bottom",
            x=0,
            xanchor="left",
            title=None,
            font=dict(color=muted, size=11),
        ),
    )
    fig.update_xaxes(
        showgrid=False,
        showline=False,
        zeroline=False,
        ticks="outside",
        tickcolor=hairline,
        tickfont=dict(color=muted, size=10),
        title=None,
    )
    fig.update_yaxes(
        showgrid=True,
        gridcolor=hairline,
        gridwidth=0.6,
        showline=False,
        zeroline=False,
        tickfont=dict(color=muted, size=10),
        title=None,
    )
    for trace in fig.data:
        if hasattr(trace, "line"):
            trace.line.width = 1.5
        if getattr(trace, "fill", None) in ("tozeroy", "tonexty"):
            trace.fillcolor = "rgba(51,65,85,0.08)"
    return fig


def card(title, fig, key, height=300, legend=False, note="", how=""):
    """Chart in a bordered card. Write title as a question and pass how= as one 'How to read this' line."""
    with st.container(border=True, key=f"nwcard_{key}"):
        hint = (
            f'<span style="color:var(--nw-muted);font-size:.72rem;float:right">'
            f'{esc(note)}</span>'
            if note else ""
        )
        st.markdown(
            f'<div class="nw-section-title">{esc(title)}{hint}</div>',
            unsafe_allow_html=True,
        )
        if how:
            st.markdown(f'<div class="nw-how">{esc(how)}</div>', unsafe_allow_html=True)
        st.plotly_chart(style(fig, height, legend), key=key)

# ==================================================
# Shared pieces added for plan section 4 (readability). Owner: Member 2.
# ==================================================

# Fixed colour meaning for tracker categories (all in the red family, because red = tracker).
CATEGORY_COLOR = {
    "Advertising": "#DC2626", "Analytics": "#B91C1C", "Telemetry": "#991B1B",
    "Social": "#7F1D1D", "Other": "#450A0A", "Normal": "#64748B",
    "Local": "#94A3B8", "Unclassified": AMBER,
}

# One glossary for the Help page and for tooltips (ui.term("flow")).
GLOSSARY = {
    "Flow": "All packets between one application and one destination (IP address and port) in a "
            "5-second window. NetWatch stores traffic as flows, not single packets.",
    "Destination": "The remote computer your laptop talked to, identified by its IP address and, when "
                   "known, its domain name (for example www.youtube.com).",
    "Upload / Download": "Upload is data your laptop sent out. Download is data it received.",
    "Tracker": "A server whose job is to follow what you do across apps and websites, for advertising, "
               "analytics or social networks. NetWatch recognises them from public blocklists "
               "(Disconnect, StevenBlack) plus a short list of telemetry endpoints.",
    "Telemetry": "Usage and diagnostic reports that an application sends to its maker in the background, "
                 "for example Windows, Edge or VS Code reporting crashes and feature use.",
    "HTTPS (port 443)": "Encrypted web traffic. Anyone in between can see where it goes and how much, "
                        "but not what is inside.",
    "HTTP (port 80)": "Unencrypted web traffic. The content can be read by anyone on the path.",
    "QUIC (HTTP/3)": "A newer, faster form of encrypted web traffic that runs over UDP port 443. "
                     "YouTube and Google services use it a lot.",
    "DNS": "The internet's phone book: it turns a name like google.com into an IP address. "
           "NetWatch reads these answers to put names on destinations.",
    "Unknown application": "Traffic NetWatch could not match to a program, usually because the "
                           "connection closed before it was checked, or it belongs to the system itself.",
    "Bulk download": "A single very large transfer, such as a system update, that can make every "
                     "other application look tiny. Use 'Hide bulk downloads' to see the rest.",
    "KB/s and Mbps": "Two ways to write speed. KB/s is kilobytes per second (file sizes). Mbps is "
                     "megabits per second, which internet providers use. 1 MB/s = 8 Mbps.",
}

LIMITS = ("Payloads are encrypted, so NetWatch sees who and how much, never what. "
          "Locations are approximate (city level, from ipwho.is). "
          "'unknown' means the application could not be identified. "
          "Looking up a location sends the destination IP address to ipwho.is.")


def term(name):
    """Glossary text for a help= tooltip."""
    return GLOSSARY.get(name, "")


# ---------- units ----------

UNITS = ("KB/s", "Mbps")


def unit_toggle(label="Speed unit"):
    """Radio that switches between KB/s and Mbps. The choice is shared by every page."""
    st.session_state.setdefault("nw_unit", UNITS[0])
    return st.radio(label, UNITS, horizontal=True, key="nw_unit", help=term("KB/s and Mbps"))


def current_unit():
    return st.session_state.get("nw_unit", UNITS[0])


def rate_factor(unit=None):
    """Multiply bytes per second by this to get the chosen unit. Returns (factor, label)."""
    unit = unit or current_unit()
    return (8 / 1_000_000, "Mbps") if unit == "Mbps" else (1 / 1024, "KB/s")


def rate(bytes_per_s, unit=None):
    """Readable speed: '512 KB/s', '3.4 MB/s' or '27.2 Mbps'."""
    bps = max(float(bytes_per_s or 0), 0.0)
    if (unit or current_unit()) == "Mbps":
        return f"{bps * 8 / 1_000_000:.2f} Mbps" if bps * 8 < 10_000_000 else f"{bps * 8 / 1_000_000:.1f} Mbps"
    kb = bps / 1024
    return f"{kb:.1f} KB/s" if kb < 1024 else f"{kb / 1024:.1f} MB/s"


def size(n):
    """Readable size. Same as human(); never shows raw byte counts above 1 KB."""
    return human(n or 0)


# ---------- change versus the previous period ----------

def delta(current, previous, period="previous period", higher_is_bad=None):
    """
    HTML line such as '▲ 12% vs previous 5 min'. Pass the same measure for the window just
    before the current one.
    higher_is_bad: None = neutral blue (traffic volume), True = rise is red (alerts, trackers),
    False = rise is green (attribution coverage).
    """
    current, previous = float(current or 0), float(previous or 0)
    if previous == 0:
        text = "no data in the previous period" if current == 0 else f"new versus {period}"
        return f'<div class="nw-delta">{text}</div>'
    pct = 100 * (current - previous) / previous
    if abs(pct) < 1:
        return f'<div class="nw-delta">about the same as {period}</div>'
    up = pct > 0
    if higher_is_bad is None:
        color = "#0F172A"
    else:
        color = RED_TEXT if up == bool(higher_is_bad) else GREEN_TEXT
    return (f'<div class="nw-delta"><span style="color:{color}">{"▲" if up else "▼"} {abs(pct):.0f}%</span>'
            f' vs {period}</div>')


# ---------- text blocks ----------

def insight(lines, title="Key insights"):
    """
    Box at the top of a page with 3 or 4 sentences built from live data.
    lines: list of strings (may contain <b>..</b>; escape any raw names with esc()).
    """
    lines = [l for l in lines if l]
    if not lines:
        lines = ["Not enough traffic in this window yet. Insights appear after a minute of activity."]
    items = "".join(f"<li>{l}</li>" for l in lines[:4])
    st.markdown(f'<div class="nw-insight"><div class="h">💡 {title}</div><ul>{items}</ul></div>',
                unsafe_allow_html=True)


def how_to_read(text):
    """Collapsed 'How to read this page' explainer. text may use Markdown."""
    with st.expander("How to read this page"):
        st.markdown(text)


def question(title, how=""):
    """Section title written as a question, with one 'How to read this' line under it."""
    st.markdown(f'<div class="nw-section-title">{esc(title)}</div>', unsafe_allow_html=True)
    if how:
        st.markdown(f'<div class="nw-how">{esc(how)}</div>', unsafe_allow_html=True)


def empty(message="None detected in this window."):
    """Use instead of a blank chart or a misleading zero."""
    st.markdown(f'<div class="nw-empty">{esc(message)}</div>', unsafe_allow_html=True)


def legend(items):
    """Small colour legend. items: list of (label, colour)."""
    spans = "".join(f'<span><i style="background:{c}"></i>{esc(l)}</span>' for l, c in items)
    st.markdown(f'<div class="nw-legend">{spans}</div>', unsafe_allow_html=True)


def footer(extra=""):
    """One-line statement of NetWatch's limits. Call last on every page."""
    st.markdown(f'<div class="nw-footer">ⓘ {LIMITS}{" " + esc(extra) if extra else ""}</div>',
                unsafe_allow_html=True)


# ---------- misc ----------

def flag(country_code):
    """Emoji flag for a two-letter country code ('PK' -> 🇵🇰). Empty for LAN or unknown."""
    cc = str(country_code or "").upper()
    if len(cc) != 2 or not cc.isalpha():
        return ""
    return chr(0x1F1E6 + ord(cc[0]) - 65) + chr(0x1F1E6 + ord(cc[1]) - 65)


def pct(part, whole):
    """Safe percentage."""
    return 100.0 * float(part or 0) / float(whole) if whole else 0.0


# ---------- compatibility with streamlit-plotly-events ----------

def _plain(obj):
    """Turns Plotly 6+ binary arrays ({'dtype', 'bdata'}) back into plain lists."""
    if isinstance(obj, dict):
        if "bdata" in obj and "dtype" in obj:
            import base64
            import numpy as np
            arr = np.frombuffer(base64.b64decode(obj["bdata"]), dtype=np.dtype(obj["dtype"]))
            if obj.get("shape"):
                arr = arr.reshape([int(x) for x in str(obj["shape"]).split(",")])
            return arr.tolist()
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    return obj


class _LegacyFigure:
    def __init__(self, fig):
        self._fig = fig

    def to_json(self):
        import json
        return json.dumps(_plain(json.loads(self._fig.to_json())))


def legacy_fig(fig):
    """
    Wrap a figure before passing it to plotly_events(). That component bundles an old
    Plotly.js that cannot read Plotly 6+ binary arrays, so treemap sizes came out equal.
    """
    return _LegacyFigure(fig)
