# NetWatch

NetWatch captures **this laptop's real network traffic**, matches every connection to the application that made it, finds out where each destination is and whether it is a tracker, raises alerts, and shows it all on a live dashboard. Nothing is simulated.

It is built so that anyone, without a networking background, can answer five questions in about 30 seconds:

1. What is my laptop sending and receiving right now?
2. Which application uses the most data?
3. Where in the world is my data going?
4. Is anything tracking me?
5. Is anything unusual happening?

> NetWatch only **observes** your own laptop. It never blocks traffic, and it cannot read encrypted content: it sees *who* and *how much*, never *what*.

---

## 1. What you need

| | Windows | Linux |
|---|---|---|
| Python | 3.10 or newer from [python.org](https://www.python.org/downloads/) (tick "Add Python to PATH") | `python3` and `python3-venv` (`sudo apt install python3-venv`) |
| Packet capture | **[Npcap](https://npcap.com/#download)**. Tick *"Install Npcap in WinPcap API-compatible mode"*. (Wireshark installs it too.) | Nothing extra: Scapy uses raw sockets. |
| Rights | Administrator (Windows asks when NetWatch starts) | `sudo` for the capture backend only |
| Internet | Needed for locations (ipwho.is), the first tracker-list download and the map outlines | same |

Npcap's licence does not allow bundling it, so it has to be installed separately.

## 2. One-time setup

Open a terminal **in the project folder**.

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python trackers.py --update      # downloads the tracker lists into data\
```

**Linux:**
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python trackers.py --update          # downloads the tracker lists into data/
chmod +x netwatch.sh install_linux_shortcut.sh
./install_linux_shortcut.sh                    # optional: adds "NetWatch" to your app menu
```

If you skip `trackers.py --update`, the backend downloads the lists on its first start.

## 3. Starting NetWatch

A launcher starts both parts (capture backend and dashboard), waits until the dashboard is ready, and opens **http://localhost:8501** in your browser. **Keep its window open; closing it stops NetWatch.**

**Windows**, any of these:
- Double-click **`NetWatch.exe`** (after building it, see section 4), or
- Double-click **`NetWatch.bat`**, which needs no build, or
- From a terminal: `.venv\Scripts\python launcher.py`

Windows shows an Administrator prompt: click **Yes**.

**Linux**, any of these:
- `./netwatch.sh`, or
- Open **NetWatch** from the app menu (after running `install_linux_shortcut.sh`).

Type your password when `sudo` asks. Only the capture backend runs as root; the dashboard runs as you. When NetWatch stops, it gives the database and `data/` files back to your user.

**Manual start (two terminals), if you prefer:**

| | Terminal 1: capture (needs admin/root) | Terminal 2: dashboard |
|---|---|---|
| Windows | Administrator PowerShell: `.venv\Scripts\python run_backend.py` | `.venv\Scripts\python -m streamlit run app.py` |
| Linux | `sudo .venv/bin/python run_backend.py` | `.venv/bin/python -m streamlit run app.py` |

Then open http://localhost:8501.

## 4. Building `NetWatch.exe` (Windows)

Double-click **`build_windows.bat`**, or run:

```powershell
.venv\Scripts\python -m pip install pyinstaller
.venv\Scripts\python -m PyInstaller --noconfirm --onefile --console --uac-admin --name NetWatch launcher.py
copy dist\NetWatch.exe .
```

- `--uac-admin` makes Windows show the Administrator prompt when the exe starts, and both parts inherit those rights.
- The exe is only a launcher. It must stay **in the project folder** next to `app.py` and `.venv`, and it uses that `.venv` to run NetWatch.
- Antivirus programs sometimes flag PyInstaller exes as unknown. If so, allow it, or use `NetWatch.bat`, which does the same thing.
- `NetWatch.exe`, `build/` and `dist/` are in `.gitignore`. Do not commit them.

## 5. Options

Set these as environment variables before starting.

| Variable | Default | What it does |
|---|---|---|
| `NETWATCH_DB=...` | `netwatch.db` in the repository root | SQLite database path. The parent directory is created when needed. Set the same value for the backend and dashboard. |
| `NETWATCH_RETAIN_HOURS=24` | `24` | Retain flow and DNS-query rows for this many hours before pruning. |
| `NETWATCH_ALERT_DAYS=14` | `14` | Retain alerts for this many days. |
| `NETWATCH_IDLE_SECONDS=120` | `120` | Idle time required before an idle-transfer alert can fire (Windows only). |
| `NETWATCH_IDLE_BYTES=5242880` | `5 MiB` | Upload or download bytes per application in the idle-transfer window required for an alert. |
| `ENRICH_ONLINE=0` | on (`1`) | No network lookups at all (no ipwho.is, no reverse DNS, no list download). Tracker checks still work on captured DNS names; locations stay empty. |
| `NETWATCH_HOME_COUNTRY=PK` | looked up once | Your country, for the "stayed in your country / sent abroad" figures. |
| `NETWATCH_PORT=8502` | 8501 | Dashboard port used by the launcher. |
| `NETWATCH_DATA=...` | `data/` | Folder for tracker lists and enrichment state. |

Examples: PowerShell `$env:ENRICH_ONLINE="0"; .\NetWatch.bat`. Linux `ENRICH_ONLINE=0 ./netwatch.sh` (the launcher passes it through `sudo -E`). For a custom database, set `NETWATCH_DB` before starting both processes. On Linux, `launcher.py` restores ownership only for `netwatch.db*` files in the repository root; if you place the database elsewhere, restore ownership of that path yourself after stopping NetWatch.

The dashboard only listens on `127.0.0.1` (set in `.streamlit/config.toml`), because it shows private traffic details. Other devices on your Wi-Fi cannot open it.

## 6. The pages

| Page | Shows |
|---|---|
| **Home** | Answers the five questions above with traffic, applications, destinations, tracker and alert summaries, plus capture and enrichment status |
| **Live Traffic** | Current speed (KB/s or Mbps), top hosts with live rates, top protocols and applications, a clickable treemap, application and destination tables, CSV export, *Hide bulk downloads* |
| **World Map** | Arcs from your laptop to every destination (thicker = more data, red = tracker), 2D map or 3D globe, top countries, latest connections, replay of the last 3 hours |
| **Alerts** | Alerts with severity, search, privacy scorecard per application |
| **Analytics** | Protocols (including ICMP and QUIC), traffic volume, destination risk, encryption and domestic/international splits, application comparisons, hourly heatmap, and on-demand PDF export |
| **Help** | Glossary, colour meanings, how NetWatch works, its limits, enrichment status |

Colours mean the same thing everywhere: **red** = known tracker or high severity, **amber** = warning or not classified yet, **green** = download, **purple** = upload, **blue/teal** = normal.

## 7. How it works

1. **Capture** (`capture.py`): Scapy sniffs packets and groups them into *flows* (one application, one destination, 5 seconds). psutil matches each connection to its program. DNS answers give names to IP addresses.
2. **Store** (`store.py`): SQLite in WAL mode, so the backend writes while the dashboard reads. Tables include `flows`, `hosts`, `alerts`, `dns_queries`, hourly `usage_hourly` rollups, and `meta` status values. A background pruning loop runs every 10 minutes: completed flow hours are rolled up first; flows and DNS queries older than `NETWATCH_RETAIN_HOURS` (24 by default), hourly rollups older than 30 days, and alerts older than `NETWATCH_ALERT_DAYS` (14 by default) are removed. SQLite's WAL is checkpointed after pruning.
3. **Enrich** (`enrich.py`): each new public IP is looked up **once** at [ipwho.is](https://ipwho.is) (country, city, coordinates, ISP). The result is kept, so it is never looked up again. The free limit is respected (stops at 900 per day, pauses on "too many requests"). Local and multicast addresses are never sent.
4. **Classify trackers** (`trackers.py`): offline, against three sources, checked from the most specific part of the name to the least:
   1. a short hand-checked list of telemetry endpoints (Windows, Edge, VS Code, Copilot, Firefox);
   2. [Disconnect's tracking-protection list](https://github.com/disconnectme/disconnect-tracking-protection), which supplies the categories (its *Content* entries such as `youtube.com` count as **not** trackers);
   3. [StevenBlack's hosts list](https://github.com/StevenBlack/hosts).

   Categories: **Advertising, Analytics, Telemetry, Social, Other**. Non-trackers are `Normal`, LAN addresses are `Local`. Test any name with `python trackers.py v10.events.data.microsoft.com`. Refresh the lists with `python trackers.py --update`.
5. **Analyse** (`analyze.py`): alert rules are evaluated every 5 seconds. Repeats within a rule's cooldown update the existing alert's last-seen time and count rather than creating a new row:
   - **Upload spike**: warn when one 5-second app window is at least 5x that app's average over the previous 30 minutes, with at least 5 minutes of history and at least 256 KiB uploaded. Cooldown: 10 minutes.
   - **Large upload**: high severity at 5 MiB uploaded in one 5-second window. Cooldown: 10 minutes.
   - **Idle transfer**: Windows only; high severity when the user has been idle for at least `NETWATCH_IDLE_SECONDS` and one app moves at least `NETWATCH_IDLE_BYTES` up or down in 60 seconds. Cooldown: 15 minutes.
   - **Tracker upload**: warn when a classified tracker receives at least 512 KiB uploaded in one 5-second window. Cooldown: 30 minutes.
   - **First tracker contact**: alert when an app first sends to a tracker destination; Advertising and Telemetry are warnings, other tracker categories are informational. Cooldown: 24 hours.
   - **New public destination**: informational when a public IP first seen within the last 10 minutes receives at least 100 KiB from one app. Suppressed for a 10-minute startup warm-up and after a long capture gap. Cooldown: 24 hours.
6. **Dashboard** (`app.py`, `pages/`, shared design in `ui.py`): Streamlit and Plotly, refreshed every few seconds.

### Risk and privacy scores

- **Alert risk (1–10):** start at 3 for info, 5 for warn, or 7 for high; add 1 for a known tracker, 1 when the app's upload ratio is greater than 5x its recent average, and 1 when the system is idle. Cap at 10.
- **Destination risk (1–10):** start at 1; add 3 for a known tracker (and 1 more for Advertising or Telemetry), 1 when uploads exceed 80% of the destination's traffic and uploaded volume is at least 1 MiB, 1 for port 80, and 1 when the destination was first seen within the last hour. Raise the result to the highest recorded alert risk for that destination, then cap at 10.
- **Privacy score (0–100):** start at 100; subtract 40 × tracker-byte share, 15 × unencrypted HTTP (port 80) share, 2 for each known country beyond three (up to 15 points), and 15 × unattributed-byte share. Floor at 0. Grades are A (90+), B (75–89.9), C (60–74.9), D (40–59.9), and F (below 40). Overall scoring waits for complete required evidence; per-application tracker share excludes unclassified bytes.

## 8. Privacy and limits

- **Content is invisible.** Almost all traffic is encrypted (HTTPS, QUIC). NetWatch sees who and how much, never what.
- **Names can be missing.** If a browser uses encrypted DNS (DNS over HTTPS), NetWatch never sees the domain, so it cannot check it against the tracker lists.
- **Locations are approximate** (city level, where the IP is registered).
- **What leaves the laptop:** each new destination IP address is sent once to ipwho.is, plus one lookup of your own public IP to find your country. `ENRICH_ONLINE=0` turns all of this off.
- **Everything stays local:** `netwatch.db` and `data/` are in `.gitignore`. Never commit them; they contain your browsing history.

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| "No traffic captured yet" | The backend is not running or has no rights. Start it with the launcher, or as Administrator / with `sudo`. |
| Windows: the backend stops at once, or captures nothing | Install [Npcap](https://npcap.com/#download) in WinPcap-compatible mode, then restart. |
| Linux: `..venvScriptspython.exe: command not found` | That is the Windows command. On Linux use `.venv/bin/python`. |
| Linux: "attempt to write a readonly database" or permission errors | An earlier `sudo` run left root-owned files. Run `sudo chown -R $USER netwatch.db* data`. |
| Tracker share stays 0% | Run `python trackers.py --update`, restart the backend, browse a few news sites. The Help page shows whether the lists are loaded. |
| World map is blank | The map outlines come from Plotly's CDN, so the browser needs internet. |
| "Something is already running on port 8501" | NetWatch (or another Streamlit app) is still open. Close that window, or set `NETWATCH_PORT`. |
| `NetWatch.exe` is flagged by antivirus | Allow it, or use `NetWatch.bat`. |

## 10. Files

| File | Purpose |
|---|---|
| `run_backend.py` | Starts capture, enrichment and analysis |
| `capture.py`, `store.py`, `analyze.py`, `stats.py` | Capture, database, alert rules and shared calculations |
| `enrich.py`, `trackers.py` | Locations and tracker classification |
| `app.py`, `pages/`, `ui.py` | Dashboard and shared design system |
| `report_pdf.py` | On-demand Analytics PDF reports |
| `launcher.py` | Starts everything with one double-click (Windows and Linux) |
| `NetWatch.bat`, `build_windows.bat` | Windows start without build / exe build |
| `netwatch.sh`, `install_linux_shortcut.sh` | Linux start / app-menu shortcut |
| `.streamlit/config.toml` | Dark theme, dashboard on localhost only |
