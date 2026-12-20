"""NetWatch Streamlit navigation router."""
import sys
from pathlib import Path

import streamlit as st
import time


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import store  # noqa: E402
from views.home import home_page  # noqa: E402
import theme  # noqa: E402

theme.apply()


@st.cache_resource
def _initialize_database():
    """Create the database schema even when the dashboard starts without the backend."""
    store.init_db()


_initialize_database()

pages = [
    st.Page(
        home_page,
        title="Home",
        icon=":material/home:",
        default=True,
    ),
    st.Page(
        str(ROOT / "pages" / "1_Live_Traffic.py"),
        title="Live Traffic",
        icon=":material/wifi:",
    ),
    st.Page(
        str(ROOT / "pages" / "2_Map.py"),
        title="Map",
        icon=":material/public:",
    ),
    st.Page(
        str(ROOT / "pages" / "3_Alerts.py"),
        title="Alerts",
        icon=":material/notifications:",
    ),
    st.Page(
        str(ROOT / "pages" / "4_Analytics.py"),
        title="Analytics",
        icon=":material/analytics:",
    ),
    st.Page(
        str(ROOT / "pages" / "5_Help.py"),
        title="Help",
        icon=":material/help:",
    ),
]

with st.sidebar:
    st.markdown(
        f'<div style="height:96px;display:flex;align-items:center;gap:12px">'
        '<svg width="36" height="36" viewBox="0 0 64 64" aria-label="NetLens">'
        '<circle cx="32" cy="32" r="24" fill="none" stroke="#FFFFFF" stroke-width="7"/>'
        '<circle cx="32" cy="32" r="7" fill="#FF4A1C"/>'
        '</svg>'
        '<b style="color:#fff;font-size:28px;font-weight:900">NetLens</b></div>'
        f'<div style="font:700 11px monospace;text-transform:uppercase;color:#CFCBC0;letter-spacing:.08em;margin:8px 0 8px">Menu</div>',
        unsafe_allow_html=True,
    )

navigation = st.navigation(pages)

with st.sidebar:
    meta = store.get_meta_all()
    last_packet = meta.get("last_packet_ts")
    try:
        age = time.time() - float(last_packet)
    except (TypeError, ValueError):
        age = None
    if age is None:
        dot, label = "#8A867B", "Stopped"
    elif age < 15:
        dot, label = "#FF4A1C", "Capturing"
    else:
        dot, label = "#D9A21B", "Stalled"
    st.markdown(
        f'<div style="display:flex;align-items:center;gap:8px;margin-top:18px;font:700 11px monospace;text-transform:uppercase;color:#fff">'
        f'<span style="width:8px;height:8px;border-radius:50%;background:{dot}"></span>{label}</div>',
        unsafe_allow_html=True,
    )
    st.session_state.setdefault("nw_detail", "Simple")
    st.radio(
        "View",
        ("Simple", "Detailed"),
        horizontal=True,
        key="nw_detail",
        label_visibility="collapsed",
    )

navigation.run()
