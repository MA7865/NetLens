"""Page 5 - Help: how NetWatch works, what the words mean, what the colours mean, and its limits."""
import sys
import time
from datetime import datetime
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ui  # noqa: E402

ui.setup("Help")
ui.page_header("Help", "What NetWatch shows, how it works, and what every word on the dashboard means.")

# ---------- the five questions ----------
ui.question("Which page answers which question?",
            "NetWatch is built so anyone can answer these five questions in about 30 seconds.")
ui.table(["Question", "Where to look"], [
    ["What is my laptop sending and receiving right now?",
     "<b>Home</b> → Uploaded / Downloaded cards and the traffic chart. <b>Live Traffic</b> for current speed."],
    ["Which application uses the most data?",
     "<b>Home</b> → Traffic by application. <b>Live Traffic</b> → top applications and the treemap."],
    ["Where in the world is my data going?",
     "<b>World Map</b> → lines from your laptop, and the top countries list."],
    ["Is anything tracking me?",
     "Red marks anywhere. <b>Alerts</b> → privacy scorecard. <b>Analytics</b> → tracker traffic."],
    ["Is anything unusual happening?",
     "<b>Home</b> → Recent alerts. <b>Alerts</b> page for details and risk scores."],
])

st.write("")
left, right = st.columns(2)

# ---------- how it works ----------
with left.container(border=True, key="nwcard_help_how"):
    st.markdown("**How does NetWatch work?**")
    st.markdown(
        "1. **Capture.** The backend copies every packet entering or leaving this laptop (Scapy), "
        "and groups them into *flows*: one application, one destination, 5 seconds.\n"
        "2. **Match the application.** At the end of each 5-second window it asks the operating "
        "system which program owns each connection (psutil).\n"
        "3. **Name the destination.** It reads DNS answers to learn names like `www.youtube.com`. "
        "If it missed the answer, it asks reverse DNS.\n"
        "4. **Locate it.** It looks up each new public IP once at ipwho.is to get the country, city "
        "and network owner, and keeps the result.\n"
        "5. **Check for trackers.** It compares the name with public blocklists stored on this "
        "laptop. No browsing data leaves the laptop for this step.\n"
        "6. **Raise alerts.** It watches for unusual behaviour, such as large uploads or "
        "uploads to trackers.\n\n"
        "Everything shown is real traffic from this laptop. Nothing is simulated.")

# ---------- colours ----------
with right.container(border=True, key="nwcard_help_colours"):
    st.markdown("**What do the colours mean?**")
    st.markdown('<div class="nw-how">The same colour means the same thing on every page.</div>',
                unsafe_allow_html=True)
    ui.table(["Colour", "Meaning"], [
        [ui.badge("RED", ui.RED), "Known tracker, high alert, or capture/network down"],
        [ui.badge("AMBER", ui.AMBER), "Warning or not classified yet"],
        [ui.badge("GREEN", ui.GREEN), "Capture running or healthy status"],
        [ui.badge("INK", ui.BLUE), "Download"],
        [ui.badge("SLATE", ui.PURPLE), "Upload (dashed where shown)"],
        [ui.badge("GREY", ui.CATEGORY_COLOR["Normal"]), "Normal traffic"],
    ])
    st.markdown("**Tracker categories**")
    ui.table(["Category", "What it means"], [
        [ui.badge("Advertising", ui.CATEGORY_COLOR["Advertising"]), "Ad networks that build a profile to target ads"],
        [ui.badge("Analytics", ui.CATEGORY_COLOR["Analytics"]), "Services that measure what you click and read"],
        [ui.badge("Telemetry", ui.CATEGORY_COLOR["Telemetry"]), "Apps reporting usage and crashes to their maker"],
        [ui.badge("Social", ui.CATEGORY_COLOR["Social"]), "Social networks that follow you across other sites"],
        [ui.badge("Other", ui.CATEGORY_COLOR["Other"]), "Fingerprinting, cryptomining or known bad domains"],
    ])

# ---------- glossary ----------
st.write("")
with st.container(border=True, key="nwcard_help_glossary"):
    st.markdown("**What do the words mean?**")
    cols = st.columns(2)
    for i, (word, meaning) in enumerate(ui.GLOSSARY.items()):
        cols[i % 2].markdown(f"**{word}**  \n{meaning}")

# ---------- limits ----------
st.write("")
with st.container(border=True, key="nwcard_help_limits"):
    st.markdown("**What NetWatch cannot see, and what it sends out**")
    st.markdown(
        "- **Content is hidden.** Almost all traffic is encrypted (HTTPS, QUIC), so NetWatch sees *who* "
        "and *how much*, never *what*. It cannot read messages, pages or passwords.\n"
        "- **Names can be missing.** If a browser uses encrypted DNS (DNS over HTTPS), NetWatch never "
        "sees the name, so it cannot check that destination against the tracker lists.\n"
        "- **Locations are approximate.** They are city level and show where the server is registered. "
        "Big companies often appear in the USA even when the server is closer.\n"
        "- **Tracker lists are not perfect.** A site that is not on a list is not proven safe, and the "
        "category is the list's judgement.\n"
        "- **It only observes.** NetWatch never blocks anything.\n"
        "- **What leaves this laptop:** each new destination IP address is sent once to ipwho.is to find "
        "its location. Set `ENRICH_ONLINE=0` before starting the backend to turn this off.")

# ---------- live backend status ----------
st.write("")
with st.container(border=True, key="nwcard_help_status"):
    st.markdown("**Is the enrichment working?**")
    try:
        import enrich  # noqa: E402
        s = enrich.status()
    except Exception as error:      # the page must still load if enrichment is missing
        s = None
        ui.empty(f"Enrichment status unavailable: {error}")
    if s:
        lists = s.get("lists") or {}
        updated = s.get("updated")
        age = f"{int(time.time() - updated)} s ago" if updated else "never (is the backend running?)"
        paused = s.get("paused_until")
        ui.table(["Item", "Value"], [
            ["Online lookups", "on (ipwho.is)" if s.get("online") else "off (ENRICH_ONLINE=0)"],
            ["Destinations waiting for enrichment",
             "n/a, database not reachable" if s.get("backlog") is None else str(s["backlog"])],
            ["Location lookups used today", f"{s.get('lookups_today', 'n/a')} of {s.get('daily_limit')}"],
            ["Lookups paused", datetime.fromtimestamp(paused).strftime("until %H:%M") if paused else "no"],
            ["Your country (for domestic vs international)",
             f"{ui.flag(s.get('home_country'))} {ui.esc(s.get('home_country') or 'not known yet')}"],
            ["Tracker lists loaded",
             f"{lists.get('disconnect', 0):,} Disconnect · {lists.get('hosts', 0):,} StevenBlack · "
             f"{lists.get('telemetry', 0)} telemetry" if lists else "n/a, waiting for the backend"],
            ["Status last written by the backend", age],
        ])
        if lists and not lists.get("disconnect") and not lists.get("hosts"):
            st.warning("No blocklists found in data/. Run `python trackers.py --update` once.")

ui.footer()
