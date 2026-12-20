"""NetWatch Streamlit navigation router."""
import sys
from pathlib import Path

import streamlit as st


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import store  # noqa: E402
import ui  # noqa: E402
from views.home import home_page  # noqa: E402


@st.cache_resource
def _initialize_database():
    """Create the database schema even when the dashboard starts without the backend."""
    store.init_db()


_initialize_database()
st.logo(str(ROOT / "assets" / "logo.svg"), size="small")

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
ui.app_sidebar(store)
navigation.run()
