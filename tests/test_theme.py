import importlib
import os
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]


def test_theme_apply_is_idempotent_and_off_is_noop(monkeypatch):
    monkeypatch.delenv("NETWATCH_THEME", raising=False)
    theme = importlib.import_module("theme")
    theme.apply()
    theme.apply()

    monkeypatch.setenv("NETWATCH_THEME", "off")
    off = importlib.import_module("theme")
    off.apply()


def test_theme_css_tokens_and_no_remote_urls():
    theme = importlib.import_module("theme")
    css = theme.CSS
    assert css.lstrip().startswith("<style>")
    assert "<style>@font-face" in css or "<style>" in css
    assert '[data-testid="stHeader"] {background:transparent' in css
    assert '[data-testid="stHeader"], #stDecoration' not in css
    assert 'label[data-testid="stRadioOption"] p' in css
    assert '[data-testid="stSidebarNav"] {display:none' in css
    assert '[data-testid="stPageLink"] a[aria-current="page"]' in css
    assert '--text-color:#1F1E1B' in css
    assert 'label[data-testid="stRadioOption"][data-selected]' in css
    assert 'flex-direction:row !important' in css
    assert 'flex:0 0 49% !important;width:49% !important' in css
    assert '[data-testid="stSidebarCollapseButton"] button[aria-label="Expand sidebar"]' in css
    assert '[data-testid="stTextInput"] input::placeholder' in css
    assert ".nw-table-wrap" in css
    assert "height:auto;border-bottom:1px solid #ECE8DE" in css
    assert 'font-family:"Inter","Segoe UI",system-ui,sans-serif' in css
    assert ".stMarkdown, p, label, button, input, select, textarea" in css
    assert "[data-testid=\"stHeading\"] h1" in css
    assert "font-weight:700 !important;line-height:1.25" in css
    assert ".nw-kpi .t {font-weight:700;}" in css
    for token in (
        "#EEEBE3", "#FAF8F3", "#E8E4D9", "#1F1E1B", "#6B675F",
        "#8A867B", "#FF4A1C", "#2F8F5B", "#D9A21B",
    ):
        assert token in css
    assert "http://" not in css.lower()
    assert "https://" not in css.lower()


def test_netlens_headline_states():
    from netlens_text import headline

    empty = headline(pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}, page="home")
    assert empty["line1"] == "Waiting for traffic."

    now = __import__("time").time()
    stalled = headline(
        pd.DataFrame({"dst_ip": ["8.8.8.8"], "process": ["Browser"], "total": [100]}),
        pd.DataFrame(),
        pd.DataFrame(),
        {"last_packet_ts": now - 30},
        {"online": True},
    )
    assert stalled["line1"] == "Capture stalled."

    destinations = pd.DataFrame({
        "dst_ip": ["1.1.1.1"],
        "process": ["Browser"],
        "total": [100],
        "is_tracker": [None],
    })
    checking = headline(destinations, pd.DataFrame(), pd.DataFrame(), {}, {"online": True})
    assert checking["line1"] == "1 destination."
    assert checking["line2"] == "Checking trackers..."

    zero = pd.DataFrame({
        "dst_ip": ["1.1.1.1"],
        "process": ["Browser"],
        "total": [100],
        "is_tracker": [0],
    })
    assert headline(zero, pd.DataFrame(), pd.DataFrame(), {}, {"online": False})["line2"] == "Zero trackers."

    one_tracker = pd.DataFrame({
        "dst_ip": ["1.1.1.1"],
        "process": ["Browser"],
        "total": [100],
        "is_tracker": [1],
    })
    assert headline(one_tracker, pd.DataFrame(), pd.DataFrame(), {}, {"online": False})["line2"] == "1 known tracker."

    several = pd.DataFrame({
        "dst_ip": ["1.1.1.1", "2.2.2.2"],
        "process": ["Browser", "Browser"],
        "total": [100, 100],
        "is_tracker": [1, 1],
    })
    assert headline(several, pd.DataFrame(), pd.DataFrame(), {}, {"online": False})["line2"] == "2 known trackers."

    unknown = pd.DataFrame({
        "dst_ip": ["1.1.1.1", "2.2.2.2"],
        "process": ["unknown", "Browser"],
        "total": [80, 20],
        "is_tracker": [0, 0],
    })
    assert "Most traffic" in headline(unknown, pd.DataFrame(), pd.DataFrame(), {}, {"online": False})["sub"]

    hostile = pd.DataFrame({
        "dst_ip": ["1.1.1.1"],
        "process": ["<script>alert(1)</script>"],
        "total": [100],
        "is_tracker": [0],
    })
    result = headline(hostile, pd.DataFrame(), pd.DataFrame(), {}, {"online": False})
    assert "<script>" not in result["sub"]
    assert "&lt;script&gt;" in result["sub"]


def test_apptest_empty_database_matrix(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    os.environ["NETWATCH_DB"] = str(tmp_path / "empty.db")
    os.environ["NETWATCH_THEME"] = "on"

    targets = [
        ROOT / "app.py",
        ROOT / "views" / "home.py",
        ROOT / "pages" / "3_Alerts.py",
        ROOT / "pages" / "4_Analytics.py",
    ]
    for target in targets:
        test = AppTest.from_file(str(target))
        test.run(timeout=20)
        assert not test.exception
