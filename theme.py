import base64
import os
from pathlib import Path

import streamlit as st


ROOT = Path(__file__).resolve().parent
OFF = str(os.environ.get("NETWATCH_THEME", "")).strip().lower() == "off"


def _font_css():
    parts = []
    for family, filename in (
        ("Inter", "Inter.woff2"),
        ("JetBrains Mono", "JetBrainsMono.woff2"),
    ):
        path = ROOT / "assets" / "fonts" / filename
        if not path.exists():
            continue
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        parts.append(
            "@font-face{font-family:%s;src:url(data:font/woff2;base64,%s) format('woff2');"
            "font-style:normal;font-weight:100 900;font-display:swap;}" % (family, encoded)
        )
    return "".join(parts)


CSS = r"""
<style>""" + _font_css() + r"""
@media (prefers-reduced-motion: no-preference) {
  * { transition: background-color 120ms ease, transform 120ms ease; }
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
:root {
  --nl-page:#EEEBE3; --nl-panel:#FAF8F3; --nl-well:#E8E4D9;
  --nl-border:#DCD8CC; --nl-rule:#D8D4C8; --nl-ink:#1F1E1B;
  --nl-muted:#6B675F; --nl-decor:#8A867B; --nl-signal:#FF4A1C;
  --nl-ok:#2F8F5B; --nl-warning:#D9A21B;
  --text-color:#1F1E1B !important; --primary-color:#1F1E1B !important;
  --background-color:#EEEBE3 !important; --secondary-background-color:#FAF8F3 !important;
  --border-color:#D8D4C8 !important; color-scheme:light;
}
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
  --text-color:#1F1E1B !important;--primary-color:#1F1E1B !important;
  --background-color:#EEEBE3 !important;--secondary-background-color:#FAF8F3 !important;
  color:#1F1E1B !important;
}
html, body, [data-testid="stAppViewContainer"] {
  background:#EEEBE3 !important;
  background-image:linear-gradient(rgba(31,30,27,.055) 1px,transparent 1px),linear-gradient(90deg,rgba(31,30,27,.055) 1px,transparent 1px) !important;
  background-size:32px 32px !important;
  color:#1F1E1B !important;
  font-family:"Inter","Segoe UI",system-ui,sans-serif;
}
[data-testid="stHeader"] {background:transparent !important;}
[data-testid="stToolbar"] {visibility:visible !important;background:transparent !important;}
[data-testid="stMainMenuButton"], [data-testid="stBaseButton-header"], [data-testid="stDeployButton"], #stDecoration, footer {display:none !important;}
[data-testid="stMain"] p, [data-testid="stMain"] label,
[data-testid="stMain"] [data-testid="stWidgetLabel"] {color:#1F1E1B !important;opacity:1 !important;}
[data-testid="stSidebarNav"] {display:none !important;}
[data-testid="stSidebar"] {width:232px !important;background:#1F1E1B !important;border-right:0 !important;}
[data-testid="stSidebarContent"] {background:#1F1E1B !important;color:#CFCBC0;}
[data-testid="stSidebarCollapseButton"] {display:flex !important;visibility:visible !important;opacity:1 !important;}
[data-testid="stSidebarCollapseButton"] button[aria-label="Collapse sidebar"],
[data-testid="stSidebarCollapseButton"] button[aria-label="Expand sidebar"] {
  display:inline-flex !important;visibility:visible !important;opacity:1 !important;
  color:#1F1E1B !important;background:#FAF8F3 !important;border:1px solid #D8D4C8 !important;
  border-radius:12px !important;min-width:40px;min-height:40px;pointer-events:auto !important;
}
[data-testid="stSidebarUserContent"] {padding:18px 16px 24px !important;}
.nl-brand {height:70px;display:flex;align-items:center;gap:12px;color:#FFFFFF;font-size:28px;font-weight:900;}
.nl-menu-label {margin:8px 0 10px;color:#CFCBC0;font:700 11px "JetBrains Mono","Cascadia Mono",Consolas;letter-spacing:.08em;text-transform:uppercase;}
[data-testid="stSidebar"] [data-testid="stPageLink"] {margin:2px 0;}
[data-testid="stSidebar"] [data-testid="stPageLink"] a {
  height:42px;min-height:42px;border-radius:12px;color:#CFCBC0 !important;
  font-size:16px;font-weight:700;padding:0 12px;text-decoration:none;
}
[data-testid="stSidebar"] [data-testid="stPageLink"] a:hover {background:rgba(255,255,255,.07) !important;}
[data-testid="stSidebar"] [data-testid="stPageLink"] a[aria-current="page"] {
  background:#F2F0EA !important;color:#1F1E1B !important;font-weight:800;
}
[data-testid="stSidebar"] [data-testid="stPageLink"] a:focus-visible {outline:2px solid #F2F0EA;outline-offset:2px;}
[data-testid="stSidebar"] hr {border-color:#555 !important;margin:20px 0 14px;}
.nl-capture-status {display:flex;align-items:center;gap:8px;margin:12px 0 8px;color:#FFFFFF;font:700 11px "JetBrains Mono","Cascadia Mono",Consolas;letter-spacing:.06em;text-transform:uppercase;}
.nl-capture-status span {width:8px;height:8px;border-radius:50%;flex:none;}
[data-testid="stSidebar"] div[data-testid="stRadio"] {width:100% !important;}
[data-testid="stSidebar"] div[data-testid="stRadioGroup"] {
  display:flex !important;flex-direction:row !important;align-items:center;width:100% !important;
  flex-wrap:nowrap !important;gap:0 !important;box-sizing:border-box;
  background:transparent !important;border:1px solid #555 !important;
  border-radius:999px;padding:3px;
}
[data-testid="stSidebar"] div[data-testid="stRadioGroup"] > div {
  display:flex !important;flex:0 0 49% !important;width:49% !important;max-width:49%;
  box-sizing:border-box;flex-direction:row !important;align-items:center;min-width:0;
}
[data-testid="stSidebar"] label[data-testid="stRadioOption"] {
  display:flex !important;width:100%;box-sizing:border-box;white-space:nowrap;
  justify-content:center;padding:0 4px !important;color:#CFCBC0 !important;
}
[data-testid="stSidebar"] label[data-testid="stRadioOption"] p {color:#CFCBC0 !important;}
[data-testid="stSidebar"] label[data-testid="stRadioOption"][data-selected] {background:#F2F0EA !important;color:#1F1E1B !important;}
[data-testid="stSidebar"] label[data-testid="stRadioOption"][data-selected] p {color:#1F1E1B !important;}
.block-container {max-width:1440px !important;padding:0 40px 40px !important;margin:0 auto;}
.stMarkdown, p, label, button, input, select, textarea {
  font-family:"Inter","Segoe UI",system-ui,sans-serif !important;
}
.stMarkdown p, [data-testid="stMain"] li, [data-testid="stMain"] [data-testid="stWidgetLabel"] {
  font-size:15px;line-height:1.55;
}
[data-testid="stHeading"] h1, [data-testid="stHeading"] h2,
[data-testid="stHeading"] h3, [data-testid="stHeading"] h4,
[data-testid="stHeading"] h5, [data-testid="stHeading"] h6 {
  font-weight:700 !important;line-height:1.25;
}
.stMarkdown code, [data-testid="stMetricLabel"], [data-testid="stMetricValue"] {
  font-family:"JetBrains Mono","Cascadia Mono",Consolas,monospace;
}
.nw-kpi .t {font-weight:700;}
[data-testid="stVerticalBlockBorderWrapper"], [data-testid="stContainer"], .nw-panel {
  background:#FAF8F3 !important;border:1px solid #DCD8CC !important;border-radius:20px !important;
  box-shadow:0 1px 2px rgba(31,30,27,.05),0 10px 28px rgba(31,30,27,.07) !important;overflow:hidden;
}
[data-testid="stVerticalBlockBorderWrapper"] > div {padding:10px 14px;}
div[class*="st-key-nwcard"] {border-radius:20px !important;overflow:hidden;}
button, [role="button"], [data-testid="stPageLink"] {cursor:pointer;min-height:36px;}
button:active, [role="button"]:active {transform:scale(.98);}
button:focus-visible, [role="button"]:focus-visible, input:focus-visible, select:focus-visible,
[data-baseweb="radio"] input:focus-visible + div {outline:2px solid #1F1E1B !important;outline-offset:2px;}
.stButton > button, .stDownloadButton > button {height:40px;border-radius:999px !important;background:#1F1E1B !important;color:#FFFFFF !important;border:1px solid #1F1E1B !important;font-weight:800;}
.stButton > button:hover, .stDownloadButton > button:hover {background:#3A3935 !important;}
.stButton > button[kind="secondary"], button[kind="secondary"] {background:#FAF8F3 !important;color:#1F1E1B !important;border:1px solid #D8D4C8 !important;}
button:disabled {opacity:.45 !important;cursor:not-allowed !important;}
[data-testid="stRadioGroup"] {display:flex !important;flex-direction:row !important;align-items:center;background:#FAF8F3 !important;border:1px solid #D8D4C8 !important;border-radius:999px;padding:3px;}
[data-testid="stRadioGroup"] > div {display:flex !important;flex-direction:row !important;align-items:center;gap:2px;}
label[data-testid="stRadioOption"] {
  display:inline-flex !important;align-items:center;justify-content:center;min-height:34px;
  padding:0 12px !important;border-radius:999px !important;color:#1F1E1B !important;
  opacity:1 !important;background:transparent;
}
[data-testid="stRadioOption"] > div > div:first-child {display:none !important;}
label[data-testid="stRadioOption"] p, label[data-testid="stRadioOption"] span {
  color:#1F1E1B !important;opacity:1 !important;
}
label[data-testid="stRadioOption"][data-selected] {background:#1F1E1B !important;color:#FFFFFF !important;}
label[data-testid="stRadioOption"][data-selected] p,
label[data-testid="stRadioOption"][data-selected] span {color:#FFFFFF !important;}
[data-testid="stRadio"] [role="radiogroup"] {background:#FAF8F3 !important;border:1px solid #D8D4C8 !important;border-radius:999px;padding:3px;}
[data-testid="stRadio"] [role="radio"], [data-testid="stRadio"] [data-baseweb="radio"] {
  border-radius:999px;margin:0 2px;color:#1F1E1B !important;opacity:1 !important;
}
[data-testid="stRadio"] [role="radio"] p, [data-testid="stRadio"] [data-baseweb="radio"] p,
[data-testid="stRadio"] [role="radio"] span, [data-testid="stRadio"] [data-baseweb="radio"] span {
  color:#1F1E1B !important;opacity:1 !important;
}
[data-testid="stRadio"] [role="radio"][aria-checked="true"],
[data-testid="stRadio"] [data-baseweb="radio"]:has(input:checked) {background:#1F1E1B !important;color:#FFFFFF !important;}
[data-testid="stRadio"] [role="radio"][aria-checked="true"] p,
[data-testid="stRadio"] [data-baseweb="radio"]:has(input:checked) p {color:#FFFFFF !important;}
[data-testid="stRadio"] [data-baseweb="radio"] > div:first-child {display:none !important;}
[data-testid="stRadio"] label, [data-testid="stRadio"] [role="radio"] {font-family:"JetBrains Mono","Cascadia Mono",Consolas,monospace;font-size:11px;text-transform:uppercase;}
[data-baseweb="input"] > div, [data-baseweb="select"] > div, [data-testid="stTextInput"] input,
[data-testid="stSelectbox"] > div > div {background:#FAF8F3 !important;border-color:#D8D4C8 !important;border-radius:12px !important;}
[data-testid="stTextInput"] input {
  color:#1F1E1B !important;caret-color:#1F1E1B !important;
  font-family:"Inter","Segoe UI",system-ui,sans-serif !important;
}
[data-testid="stTextInput"] input::placeholder {color:#6B675F !important;opacity:1 !important;}
[data-baseweb="popover"], [data-baseweb="menu"] {background:#FAF8F3 !important;border:1px solid #DCD8CC !important;border-radius:14px !important;box-shadow:0 10px 28px rgba(31,30,27,.07) !important;}
[data-testid="stTooltipContent"], [role="tooltip"] {background:#1F1E1B !important;color:#FFFFFF !important;border-radius:10px !important;}
[data-testid="stExpander"], details {background:#FAF8F3 !important;border:1px solid #DCD8CC !important;border-radius:14px !important;}
[data-testid="stToast"] {background:#1F1E1B !important;color:#FFFFFF !important;border-radius:999px !important;}
* {scrollbar-color:#8A867B #E8E4D9;scrollbar-width:thin;}
.nw-header {height:68px;border-bottom:1px solid #D8D4C8;display:flex;align-items:center;justify-content:space-between;}
.nw-header-label {font:700 11px "JetBrains Mono","Cascadia Mono",Consolas;letter-spacing:.08em;text-transform:uppercase;color:#6B675F;}
.nw-headline {height:244px;padding-top:34px;}
.nw-headline .label {font:700 11px "JetBrains Mono","Cascadia Mono",Consolas;letter-spacing:.08em;text-transform:uppercase;color:#6B675F;}
.nw-headline h1 {font-size:84px;line-height:.95;font-weight:900;letter-spacing:-.04em;margin:10px 0 8px;}
.nw-headline .line2 {font-size:84px;line-height:.95;font-weight:500;letter-spacing:-.04em;margin:0;}
.nw-headline .line2.orange {border-bottom:6px solid #FF4A1C;display:inline-block;}
.nw-headline .line2.charcoal {border-bottom:4px solid #1F1E1B;display:inline-block;}
.nw-headline .sub {font:700 14px "JetBrains Mono","Cascadia Mono",Consolas;margin-top:16px;color:#1F1E1B;}
.nw-metric-strip {height:164px;display:grid;grid-template-columns:repeat(4,1fr);background:#FAF8F3;border:1px solid #DCD8CC;border-radius:20px;overflow:hidden;box-shadow:0 1px 2px rgba(31,30,27,.05),0 10px 28px rgba(31,30,27,.07);}
.nw-metric {position:relative;padding:18px 20px;border-right:1px solid #E6E2D7;}
.nw-metric:last-child {border-right:0;}
.nw-metric.alerts {background:#1F1E1B;color:#FFFFFF;}
.nw-metric-label {font:700 11px "JetBrains Mono","Cascadia Mono",Consolas;text-transform:uppercase;letter-spacing:.08em;color:#6B675F;}
.nw-metric.alerts .nw-metric-label {color:#CFCBC0;}
.nw-metric-value {font-size:64px;line-height:1;font-weight:900;letter-spacing:-.035em;margin-top:10px;}
.nw-metric-unit {font-size:22px;margin-left:6px;}
.nw-metric-note {font:700 12px "JetBrains Mono","Cascadia Mono",Consolas;margin-top:13px;}
.nw-panel {background:#FAF8F3;border:1px solid #DCD8CC;border-radius:20px;box-shadow:0 1px 2px rgba(31,30,27,.05),0 10px 28px rgba(31,30,27,.07);overflow:hidden;}
.nw-panel-head {height:56px;padding:0 18px;display:flex;align-items:center;border-bottom:1px solid #E6E2D7;}
.nw-panel-title {font-size:18px;font-weight:900;}
.nw-panel-index {font:700 11px "JetBrains Mono","Cascadia Mono",Consolas;color:#8A867B;margin-left:8px;}
.nw-panel-side {margin-left:auto;font:700 11px "JetBrains Mono","Cascadia Mono",Consolas;color:#6B675F;text-transform:uppercase;letter-spacing:.08em;}
.nw-well {background:#E8E4D9;border:1px solid #D3CFC3;border-radius:14px;margin:16px;height:300px;overflow:hidden;}
.nw-row {height:54px;display:grid;align-items:center;border-bottom:1px solid #ECE8DE;padding:0 18px;}
.nw-row:last-child {border-bottom:0;}
.nw-footer {height:48px;border-top:1px solid #D8D4C8;display:flex;align-items:center;justify-content:space-between;color:#6B675F;font:700 11px "JetBrains Mono","Cascadia Mono",Consolas;}
.nw-footer-pill {background:#1F1E1B;color:#FFFFFF;border-radius:999px;padding:7px 12px;}
.nw-empty {text-align:center;color:#6B675F;font:700 14px "JetBrains Mono","Cascadia Mono",Consolas;padding:44px 16px;}
.nw-table-wrap {width:100%;max-width:100%;overflow-x:auto;overscroll-behavior-x:contain;}
.nw-table {width:100%;min-width:100%;table-layout:auto;border-collapse:collapse;background:#FAF8F3;}
.nw-table th {min-width:88px;background:#E8E4D9;color:#6B675F;font:700 12px "Inter","Segoe UI",system-ui,sans-serif;text-transform:uppercase;letter-spacing:.06em;text-align:left;line-height:1.35;padding:12px 14px;border-bottom:1px solid #D8D4C8;vertical-align:top;}
.nw-table td {height:auto;border-bottom:1px solid #ECE8DE;padding:12px 14px;font:500 14px "Inter","Segoe UI",system-ui,sans-serif;line-height:1.45;vertical-align:top;overflow-wrap:anywhere;}
.nw-table tr:hover td {background:#F1EEE6;}
@media (min-width:800px) and (max-width:1279px) {
  .block-container {padding-left:24px !important;padding-right:24px !important;}
  .nw-headline h1,.nw-headline .line2 {font-size:64px;}
  .nw-metric-strip {height:auto;grid-template-columns:repeat(2,1fr);}
  .nw-metric {min-height:164px;}
}
@media (max-width:799px) {
  [data-testid="stSidebar"] {width:232px !important;}
  .block-container {padding:0 16px 32px !important;}
  .nw-table {min-width:900px;}
  .nw-headline {height:auto;min-height:180px;}
  .nw-headline h1,.nw-headline .line2 {font-size:44px;}
  .nw-metric-strip {height:auto;grid-template-columns:1fr;}
  .nw-metric {min-height:164px;border-right:0;border-bottom:1px solid #E6E2D7;}
  .nw-row {grid-template-columns:auto 1fr auto !important;}
  [data-testid="stMainBlockContainer"] {overflow-x:hidden;}
}
</style>
"""


def apply():
    if str(os.environ.get("NETWATCH_THEME", "")).strip().lower() == "off":
        return
    try:
        import ui

        if getattr(apply, "_applied", False) and getattr(ui, "_NETLENS_APPLIED", False):
            return

        ui.CARD = "#FAF8F3"
        ui.BORDER = "#DCD8CC"
        ui.MUTED = "#6B675F"
        ui.BLUE = "#1F1E1B"
        ui.GREEN = "#2F8F5B"
        ui.TEAL = "#77746B"
        ui.PURPLE = "#4A4843"
        ui.ORANGE = "#FF4A1C"
        ui.RED = "#FF4A1C"
        ui.AMBER = "#D9A21B"
        ui.PALETTE = ["#1F1E1B", "#4A4843", "#77746B", "#A19D92", "#C5C1B6", "#DDD9CD"]
        ui.CATEGORY_COLOR = dict(getattr(ui, "CATEGORY_COLOR", {}), Tracker="#FF4A1C", Normal="#1F1E1B",
                                 Unclassified="#8A867B")

        ui._CSS = CSS.replace("/*FONT_CSS*/", _font_css())
        ui._CSS = ui._CSS.replace(_font_css(), _font_css())

        original_setup = ui.setup

        def setup(title):
            st.set_page_config(
                page_title="NetLens | " + str(title),
                page_icon=str(ROOT / "assets" / "favicon.png"),
                layout="wide",
                initial_sidebar_state="expanded",
            )
            st.markdown(ui._CSS, unsafe_allow_html=True)

        original_hero = ui.hero

        def hero(title, subtitle=""):
            st.markdown(
                '<div class="nw-header"><div class="nw-header-label">'
                + title + (' / ' + str(subtitle) if subtitle else "")
                + "</div><div></div></div>",
                unsafe_allow_html=True,
            )

        original_style = ui.style

        def style(fig, height=300, legend=False):
            fig.update_layout(
                height=height,
                margin=dict(l=8, r=8, t=8, b=8),
                showlegend=legend,
                colorway=ui.PALETTE,
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="#E8E4D9",
                font=dict(family="JetBrains Mono,Cascadia Mono,Consolas", color="#6B675F", size=11),
                hoverlabel=dict(
                    bgcolor="#FAF8F3",
                    bordercolor="#DCD8CC",
                    font=dict(
                        color="#1F1E1B",
                        family="JetBrains Mono, Consolas, monospace",
                        size=12,
                    ),
                    align="left",
                    namelength=-1,
                ),
                bargap=.25,
            )
            fig.update_xaxes(gridcolor="rgba(31,30,27,.14)", zeroline=False, showline=False,
                             title=None, tickfont=dict(color="#6B675F"))
            fig.update_yaxes(gridcolor="rgba(31,30,27,.14)", zeroline=False, showline=False,
                             title=None, tickfont=dict(color="#6B675F"))
            return fig

        original_card = ui.card

        def card(title, fig, key, height=300, legend=False, note="", how=""):
            with st.container(border=True, key=f"nwcard_{key}"):
                st.markdown(
                    '<div class="nw-panel-head"><span class="nw-panel-title">'
                    + ui.esc(title)
                    + '</span><span class="nw-panel-side">'
                    + ui.esc(note)
                    + "</span></div>",
                    unsafe_allow_html=True,
                )
                st.plotly_chart(style(fig, height, legend), key=key,
                                use_container_width=True, config={"displayModeBar": False})

        original_footer = ui.footer

        def footer(extra=""):
            text = (ui.LIMITS + (" " + str(extra) if extra else "")).strip()
            st.markdown(
                '<div class="nw-footer"><span>' + ui.esc(text)
                + '</span><span class="nw-footer-pill">NetLens</span></div>',
                unsafe_allow_html=True,
            )

        original_empty = ui.empty

        def empty(message="None detected in this window."):
            st.markdown('<div class="nw-empty">' + ui.esc(message) + "</div>", unsafe_allow_html=True)

        original_insight = ui.insight

        def insight(lines, title="Key insights"):
            del title
            lines = [line for line in (lines or []) if line]
            if lines:
                st.markdown(
                    '<div class="nw-empty" style="padding:16px;text-align:left">'
                    + "<br>".join(ui.esc(line) for line in lines[:4])
                    + "</div>",
                    unsafe_allow_html=True,
                )

        original_table = ui.table

        def table(headers, rows):
            head = "".join("<th>" + ui.esc(h) + "</th>" for h in headers)
            body = "".join("<tr>" + "".join("<td>" + str(c) + "</td>" for c in r) + "</tr>" for r in rows)
            st.markdown(
                '<div class="nw-table-wrap"><table class="nw-table"><thead><tr>'
                + head + "</tr></thead><tbody>" + body + "</tbody></table></div>",
                unsafe_allow_html=True,
            )

        ui.setup = setup
        ui.hero = hero
        ui.card = card
        ui.footer = footer
        ui.empty = empty
        ui.insight = insight
        ui.table = table
        ui.style = style
        ui._NETLENS_APPLIED = True
        apply._applied = True
    except Exception:
        return
