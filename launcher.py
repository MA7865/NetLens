"""
launcher.py - one double-click starts NetWatch (capture backend + dashboard) and opens the browser.

Owner: Member 2. Works on Windows and Linux.

    Windows:  double-click NetWatch.exe (built from this file, see README) or NetWatch.bat
    Linux:    ./netwatch.sh   (or the "NetWatch" app-menu entry made by install_linux_shortcut.sh)

What it does:
1. Finds the project's virtual environment (.venv).
2. Starts run_backend.py with the rights packet capture needs:
   Windows - the whole launcher runs as Administrator (UAC prompt);
   Linux   - only the backend runs through sudo; the dashboard runs as you.
3. Starts the Streamlit dashboard on 127.0.0.1 only, waits until it answers, opens the browser.
4. Close the window or press Ctrl+C to stop both. On Linux it then gives the database and
   data/ files back to your user, so a later run without sudo can still write them.
"""
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

IS_WINDOWS = platform.system() == "Windows"
FROZEN = getattr(sys, "frozen", False)                       # True inside NetWatch.exe
ROOT = Path(sys.executable if FROZEN else __file__).resolve().parent
PY = ROOT / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
HOST, PORT = "127.0.0.1", int(os.environ.get("NETWATCH_PORT", "8501"))
URL = f"http://localhost:{PORT}"
NPCAP_URL = "https://npcap.com/#download"


def pause_and_exit(message, code=1):
    print("\n" + message)
    if IS_WINDOWS or not sys.stdin.isatty():
        try:
            input("\nPress Enter to close.")
        except EOFError:
            pass
    sys.exit(code)


def port_open(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, port)) == 0


# --------------------------------------------------
# Checks
# --------------------------------------------------

def check_venv():
    if PY.exists():
        return
    if IS_WINDOWS:
        steps = ("  python -m venv .venv\n"
                 "  .venv\\Scripts\\pip install -r requirements.txt")
    else:
        steps = ("  python3 -m venv .venv\n"
                 "  .venv/bin/pip install -r requirements.txt")
    pause_and_exit(f"Virtual environment not found at {PY}\n"
                   f"Open a terminal in {ROOT} and create it once:\n{steps}")


def is_windows_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin():
    """Shows the UAC prompt and restarts this launcher elevated (used when not built with --uac-admin)."""
    import ctypes
    if FROZEN:
        exe, params = sys.executable, ""
    else:
        exe, params = sys.executable, f'"{Path(__file__).resolve()}"'
    result = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, str(ROOT), 1)
    if result <= 32:
        pause_and_exit("NetWatch needs Administrator rights to capture traffic, and the request was refused.")
    sys.exit(0)


def check_npcap():
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    if (system32 / "Npcap").exists() or (system32 / "wpcap.dll").exists():
        return
    print("WARNING: Npcap does not seem to be installed, so packet capture will probably fail.")
    print(f"Install it from {NPCAP_URL} (tick 'WinPcap API-compatible mode'), then start NetWatch again.")
    try:
        webbrowser.open(NPCAP_URL)
    except Exception:
        pass


# --------------------------------------------------
# Starting and stopping
# --------------------------------------------------

def start_backend():
    cmd = [str(PY), "run_backend.py"]
    if not IS_WINDOWS and os.geteuid() != 0:
        if not shutil.which("sudo"):
            pause_and_exit("Packet capture needs root, and sudo was not found. Run: su -c './netwatch.sh'")
        print("Packet capture needs root. Enter your password if sudo asks for it.")
        # -E keeps variables such as ENRICH_ONLINE and NETWATCH_HOME_COUNTRY.
        if subprocess.run(["sudo", "-v"]).returncode != 0:
            pause_and_exit("sudo was refused, so the capture backend cannot start.")
        cmd = ["sudo", "-E"] + cmd
    return subprocess.Popen(cmd, cwd=ROOT)


def start_dashboard():
    cmd = [str(PY), "-m", "streamlit", "run", "app.py", "--server.headless=true",
           f"--server.address={HOST}", f"--server.port={PORT}", "--browser.gatherUsageStats=false"]
    env = dict(os.environ)
    if not IS_WINDOWS and os.geteuid() == 0 and os.environ.get("SUDO_USER"):
        # Someone ran the launcher itself with sudo: run the web server as the real user, not root.
        cmd = ["sudo", "-u", os.environ["SUDO_USER"], "-E"] + cmd
    return subprocess.Popen(cmd, cwd=ROOT, env=env)


def wait_for_dashboard(proc, seconds=60):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        if port_open(PORT):
            return True
        time.sleep(0.5)
    return port_open(PORT)


def stop(procs):
    for p in procs:
        if p and p.poll() is None:
            p.terminate()
    for p in procs:
        if p:
            try:
                p.wait(timeout=8)
            except subprocess.TimeoutExpired:
                p.kill()


def give_files_back():
    """Linux: the backend ran as root, so hand its files back to the user."""
    if IS_WINDOWS or os.geteuid() == 0:
        return
    targets = [str(p) for p in ROOT.glob("netwatch.db*")]
    if (ROOT / "data").exists():
        targets.append(str(ROOT / "data"))
    if targets:
        user = f"{os.getuid()}:{os.getgid()}"
        subprocess.run(["sudo", "-n", "chown", "-R", user] + targets,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# --------------------------------------------------
# Main
# --------------------------------------------------

def _as_interrupt(signum, frame):
    raise KeyboardInterrupt


def main():
    # Closing a Linux terminal sends SIGHUP, and `kill` sends SIGTERM. Treat both like Ctrl+C
    # so the backend and dashboard are always stopped and the files are given back.
    for name in ("SIGTERM", "SIGHUP", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), _as_interrupt)
    os.chdir(ROOT)
    print("NetWatch launcher")
    print(f"Project folder: {ROOT}")
    check_venv()

    if IS_WINDOWS:
        if not is_windows_admin():
            relaunch_as_admin()
        check_npcap()

    if port_open(PORT):
        print(f"Something is already running on port {PORT}; opening it. Close it first to restart NetWatch.")
        webbrowser.open(URL)
        pause_and_exit("", 0)

    backend = dashboard = None
    try:
        backend = start_backend()
        time.sleep(2)
        if backend.poll() is not None:
            pause_and_exit("The capture backend stopped straight away. Read the messages above."
                           + (f"\nOn Windows, check that Npcap is installed: {NPCAP_URL}" if IS_WINDOWS else ""))

        dashboard = start_dashboard()
        print("Starting the dashboard ...")
        if not wait_for_dashboard(dashboard):
            stop([backend, dashboard])
            pause_and_exit("The dashboard did not start. Read the messages above.")

        webbrowser.open(URL)
        print(f"\nNetWatch is running at {URL}")
        print("Keep this window open. Close it or press Ctrl+C to stop NetWatch.\n")

        while True:
            if backend.poll() is not None:
                print("\nThe capture backend stopped. Shutting down NetWatch.")
                break
            if dashboard.poll() is not None:
                print("\nThe dashboard stopped. Shutting down NetWatch.")
                break
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping NetWatch ...")
    finally:
        stop([dashboard, backend])
        give_files_back()
        print("NetWatch stopped.")


if __name__ == "__main__":
    main()
