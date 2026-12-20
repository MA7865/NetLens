"""ui.py - NetWatch design system: colours, CSS, KPI cards, pills, tables, chart style."""
import html
import time

import pandas as pd
import streamlit as st

CARD, BORDER, MUTED = "#121828", "#232b3d", "#8b95aa"
BLUE, GREEN, TEAL, PURPLE = "#4F8BF9", "#2BB673", "#3DD6D0", "#8B7CF6"
ORANGE, RED, AMBER = "#E8793A", "#E5484D", "#E5A93C"
SEVERITY = {"high": RED, "warn": AMBER, "info": BLUE}
GRADE = {"A": GREEN, "B": TEAL, "C": AMBER, "D": ORANGE, "F": RED}
PALETTE = [BLUE, TEAL, PURPLE, ORANGE, GREEN, AMBER, "#E86AA6", "#6FA8DC", "#9AA4B8"]

_CSS = """<style>
#MainMenu, footer {visibility: hidden;}
header[data-testid="stHeader"] {background: transparent;}
.block-container {padding: 1.8rem 2.2rem 3rem; max-width: 1500px;}
section[data-testid="stSidebar"] {background: #0d1322; border-right: 1px solid @BORDER;}
[data-testid="stSidebarNav"] a {border-radius: 10px; padding: .4rem .7rem; margin: 2px 0;}
[data-testid="stSidebarNav"] a[aria-current="page"] {background: rgba(79,139,249,.16); border-left: 3px solid @BLUE;}
h1 a, h2 a, h3 a, h4 a {display: none !important;}
div[class*="st-key-nwcard"] {background: @CARD; border: 1px solid @BORDER !important; border-radius: 14px; padding: .35rem .6rem;}
div[data-testid="stTabs"] button[aria-selected="true"] {color: @BLUE;}
.nw-hero h1 {font-size: 1.9rem; font-weight: 700; margin: 0; padding: 0;}
.nw-hero .sub {color: @MUTED; font-size: .92rem; margin: 2px 0 .9rem;}
.nw-pill {display: inline-block; padding: 3px 12px; border-radius: 999px; font-size: .75rem; font-weight: 600; border: 1px solid;}
.nw-kpi {background: @CARD; border: 1px solid @BORDER; border-radius: 14px; padding: 14px 16px; height: 100%;}
.nw-kpi .t {font-size: .8rem; color: @MUTED;}
.nw-kpi .v {font-size: 1.9rem; font-weight: 650; line-height: 1.25;}
.nw-kpi .d {font-size: .78rem; margin-bottom: 4px;}
.nw-badge {display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .72rem; font-weight: 700; letter-spacing: .03em;}
.nw-table {width: 100%; border-collapse: collapse; font-size: .86rem;}
.nw-table th {text-align: left; color: @MUTED; font-weight: 600; font-size: .7rem; text-transform: uppercase; letter-spacing: .05em; padding: 8px 10px; border-bottom: 1px solid @BORDER;}
.nw-table td {padding: 9px 10px; border-bottom: 1px solid #1a2133; vertical-align: middle;}
.nw-table tr:hover td {background: #161d30;}
.nw-bar {display: inline-block; width: 110px; height: 7px; background: #1d2538; border-radius: 99px; vertical-align: middle; overflow: hidden; margin-right: 8px;}
.nw-bar.wide {display: block; width: 100%; margin: 0;}
.nw-bar > div {height: 100%; border-radius: 99px;}
.nw-tip {color: @MUTED; cursor: help; font-size: .8rem;}
.nw-delta {font-size: .74rem; color: @MUTED; margin-bottom: 4px;}
.nw-how {color: @MUTED; font-size: .8rem; margin: -4px 0 6px;}
.nw-insight {background: linear-gradient(90deg, rgba(79,139,249,.13), rgba(79,139,249,.03));
  border: 1px solid rgba(79,139,249,.35); border-left: 4px solid @BLUE; border-radius: 12px;
  padding: 12px 16px; margin: 0 0 1rem;}
.nw-insight .h {font-weight: 700; font-size: .85rem; letter-spacing: .03em; color: @BLUE; margin-bottom: 4px;}
.nw-insight ul {margin: 0; padding-left: 1.1rem;}
.nw-insight li {margin: 3px 0; font-size: .92rem;}
.nw-empty {color: @MUTED; font-size: .86rem; padding: 14px 4px;}
.nw-footer {color: @MUTED; font-size: .76rem; border-top: 1px solid @BORDER; margin-top: 2rem; padding-top: .7rem;}
.nw-legend span {display: inline-block; margin-right: 14px; font-size: .8rem;}
.nw-legend i {display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 5px;}
</style>"""
for _token, _value in {"@CARD": CARD, "@BORDER": BORDER, "@MUTED": MUTED, "@BLUE": BLUE}.items():
    _CSS = _CSS.replace(_token, _value)


def setup(title):
    """Call first on every page, in place of st.set_page_config."""
    st.set_page_config(page_title=f"NetWatch | {title}", layout="wide")
    st.markdown(_CSS, unsafe_allow_html=True)


def hero(title, subtitle=""):
    st.markdown(f'<div class="nw-hero"><h1>{title}</h1><div class="sub">{subtitle}</div></div>',
                unsafe_allow_html=True)


def status(live):
    color, text = (GREEN, "LIVE") if live else (AMBER, "WAITING FOR TRAFFIC")
    st.markdown(f'<div style="text-align:right;margin-bottom:.6rem"><span class="nw-pill" '
                f'style="color:{color};border-color:{color}55;background:{color}1a">'
                f'● {text} &nbsp;·&nbsp; {time.strftime("%H:%M:%S")}</span></div>', unsafe_allow_html=True)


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
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2" '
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
    for col, it in zip(st.columns(len(items)), items):
        color = it.get("color", BLUE)
        value = it.get("value")
        value = "n/a" if value is None else value
        tip = (f' <span class="nw-tip" title="{esc(it["help"])}">ⓘ</span>' if it.get("help") else "")
        col.markdown(f'<div class="nw-kpi"><div class="t">{it["title"]}{tip}</div><div class="v">{value}</div>'
                     f'<div class="d" style="color:{color}">{it.get("note", "")}</div>'
                     f'{it.get("delta", "")}'
                     f'{spark(it.get("series", ()), color)}</div>', unsafe_allow_html=True)


def badge(text, color):
    return (f'<span class="nw-badge" style="background:{color}26;color:{color};'
            f'border:1px solid {color}66">{text}</span>')


def risk_circle(score):
    """Render a risk score circle: blue 1-3, amber 4-6, red 7-10."""
    try:
        numeric = float(score)
        value = int(numeric)
        if numeric != value:
            value = None
    except (TypeError, ValueError, OverflowError):
        value = None
    if value is None or not 1 <= value <= 10:
        return (
            '<span title="Risk score unavailable" style="display:inline-flex;'
            'align-items:center;justify-content:center;width:30px;height:30px;'
            'border-radius:50%;border:1px solid #8b95aa;color:#8b95aa">n/a</span>'
        )
    color = BLUE if value <= 3 else AMBER if value <= 6 else RED
    title = esc("Risk score {} of 10".format(value))
    return (
        f'<span title="{title}" style="display:inline-flex;'
        f'align-items:center;justify-content:center;width:30px;height:30px;'
        f'border-radius:50%;border:1px solid {color};background:{color}26;'
        f'color:{color};font-weight:700">{esc(value)}</span>'
    )


def bar(pct, color, wide=False):
    pct = max(0.0, min(100.0, float(pct)))
    width = max(pct, 2) if pct > 0 else 0
    return f'<span class="nw-bar{" wide" if wide else ""}"><div style="width:{width}%;background:{color}"></div></span>'


def table(headers, rows):
    """Cells must already be HTML-safe: wrap raw text in ui.esc()."""
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    st.markdown(f'<table class="nw-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>',
                unsafe_allow_html=True)


def top_other(df, label, value, n=6):
    """Keep the n biggest slices and merge the rest into 'Other' so donuts stay readable."""
    d = df.sort_values(value, ascending=False)
    if len(d) <= n:
        return d
    rest = pd.DataFrame({label: ["Other"], value: [d.iloc[n:][value].sum()]})
    return pd.concat([d.iloc[:n], rest], ignore_index=True)


def style(fig, height=300, legend=False):
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=8, b=0), showlegend=legend, colorway=PALETTE,
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color="#c5cde0", size=12), hoverlabel=dict(bgcolor=CARD),
                      legend=dict(orientation="h", y=-0.08, x=0, title=None))
    fig.update_xaxes(gridcolor=BORDER, zerolinecolor=BORDER, title=None)
    fig.update_yaxes(gridcolor=BORDER, zerolinecolor=BORDER, title=None)
    return fig


def card(title, fig, key, height=300, legend=False, note="", how=""):
    """Chart in a bordered card. Write title as a question and pass how= as one 'How to read this' line."""
    with st.container(border=True, key=f"nwcard_{key}"):
        hint = f" <span style='color:{MUTED};font-size:.8rem;float:right'>{note}</span>" if note else ""
        st.markdown(f"**{title}**{hint}", unsafe_allow_html=True)
        if how:
            st.markdown(f'<div class="nw-how">{how}</div>', unsafe_allow_html=True)
        st.plotly_chart(style(fig, height, legend), key=key)

# ==================================================
# Shared pieces added for plan section 4 (readability). Owner: Member 2.
# ==================================================

# Fixed colour meaning for tracker categories (all in the red family, because red = tracker).
CATEGORY_COLOR = {
    "Advertising": RED, "Analytics": "#F0705A", "Telemetry": "#D6457E", "Social": "#B4539C",
    "Other": "#9C3E4A", "Normal": TEAL, "Local": "#6B7590", "Unclassified": AMBER,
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
        color = BLUE
    else:
        color = RED if up == bool(higher_is_bad) else GREEN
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
    st.markdown(f"**{title}**")
    if how:
        st.markdown(f'<div class="nw-how">{how}</div>', unsafe_allow_html=True)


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
