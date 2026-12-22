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

navigation = st.navigation(pages)


@st.fragment(run_every=5)
def _capture_sidebar_status():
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
        f'<div class="nl-capture-status"><span style="background:{dot}"></span>{label}</div>',
        unsafe_allow_html=True,
    )


with st.sidebar:
    st.markdown(
        '<div class="nl-brand">'
        '<svg width="36" height="36" viewBox="0 0 64 64" aria-label="NetLens">'
        '<circle cx="32" cy="32" r="24" fill="none" stroke="#FFFFFF" stroke-width="7"/>'
        '<circle cx="32" cy="32" r="7" fill="#FF4A1C"/>'
        '</svg><span>NetLens</span></div>'
        '<div class="nl-menu-label">Menu</div>',
        unsafe_allow_html=True,
    )
    labels = ("Home", "Live traffic", "Map", "Alerts", "Analytics", "Help")
    icons = (
        ":material/home:",
        ":material/wifi:",
        ":material/public:",
        ":material/notifications:",
        ":material/analytics:",
        ":material/help:",
    )
    for page, label, icon in zip(pages, labels, icons):
        st.page_link(page, label=label, icon=icon, use_container_width=True)

    st.divider()
    _capture_sidebar_status()
    st.session_state.setdefault("nw_detail", "Simple")
    st.radio(
        "View",
        ("Simple", "Detailed"),
        horizontal=True,
        key="nw_detail",
        label_visibility="collapsed",
    )

navigation.run()
