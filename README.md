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
| `ENRICH_ONLINE=0` | on | No network lookups at all (no ipwho.is, no reverse DNS, no list download). Tracker checks still work on captured DNS names; locations stay empty. |
| `NETWATCH_HOME_COUNTRY=PK` | looked up once | Your country, for the "stayed in your country / sent abroad" figures. |
| `NETWATCH_PORT=8502` | 8501 | Dashboard port used by the launcher. |
| `NETWATCH_DATA=...` | `data/` | Folder for tracker lists and enrichment state. |

Examples: PowerShell `$env:ENRICH_ONLINE="0"; .\NetWatch.bat`. Linux `ENRICH_ONLINE=0 ./netwatch.sh` (the launcher passes it through `sudo -E`).

The dashboard only listens on `127.0.0.1` (set in `.streamlit/config.toml`), because it shows private traffic details. Other devices on your Wi-Fi cannot open it.

## 6. The pages

| Page | Shows |
|---|---|
| **Home** | Totals, traffic over time, traffic by application, recent alerts, system status |
| **Live Traffic** | Current speed (KB/s or Mbps), top hosts with live rates, top protocols and applications, a clickable treemap, application and destination tables, CSV export, *Hide bulk downloads* |
| **World Map** | Arcs from your laptop to every destination (thicker = more data, red = tracker), 2D map or 3D globe, top countries, latest connections, replay of the last 3 hours |
| **Alerts** | Alerts with severity, search, privacy scorecard per application |
| **Analytics** | Protocols, traffic volume, rankings, upload versus download, tracker traffic |
| **Help** | Glossary, colour meanings, how NetWatch works, its limits, enrichment status |

Colours mean the same thing everywhere: **red** = known tracker or high severity, **amber** = warning or not classified yet, **green** = download, **purple** = upload, **blue/teal** = normal.

## 7. How it works

1. **Capture** (`capture.py`): Scapy sniffs packets and groups them into *flows* (one application, one destination, 5 seconds). psutil matches each connection to its program. DNS answers give names to IP addresses.
2. **Store** (`store.py`): SQLite in WAL mode, so the backend writes while the dashboard reads. Tables: `flows`, `hosts`, `alerts`.
3. **Enrich** (`enrich.py`): each new public IP is looked up **once** at [ipwho.is](https://ipwho.is) (country, city, coordinates, ISP). The result is kept, so it is never looked up again. The free limit is respected (stops at 900 per day, pauses on "too many requests"). Local and multicast addresses are never sent.
4. **Classify trackers** (`trackers.py`): offline, against three sources, checked from the most specific part of the name to the least:
   1. a short hand-checked list of telemetry endpoints (Windows, Edge, VS Code, Copilot, Firefox);
   2. [Disconnect's tracking-protection list](https://github.com/disconnectme/disconnect-tracking-protection), which supplies the categories (its *Content* entries such as `youtube.com` count as **not** trackers);
   3. [StevenBlack's hosts list](https://github.com/StevenBlack/hosts).

   Categories: **Advertising, Analytics, Telemetry, Social, Other**. Non-trackers are `Normal`, LAN addresses are `Local`. Test any name with `python trackers.py v10.events.data.microsoft.com`. Refresh the lists with `python trackers.py --update`.
5. **Analyse** (`analyze.py`): rules that raise alerts.
6. **Dashboard** (`app.py`, `pages/`, shared design in `ui.py`): Streamlit and Plotly, refreshed every few seconds.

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
| `capture.py`, `store.py`, `analyze.py` | Capture, database, alert rules |
| `enrich.py`, `trackers.py` | Locations and tracker classification |
| `app.py`, `pages/`, `ui.py` | Dashboard and shared design system |
| `launcher.py` | Starts everything with one double-click (Windows and Linux) |
| `NetWatch.bat`, `build_windows.bat` | Windows start without build / exe build |
| `netwatch.sh`, `install_linux_shortcut.sh` | Linux start / app-menu shortcut |
| `.streamlit/config.toml` | Dark theme, dashboard on localhost only |
