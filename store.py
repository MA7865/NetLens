
"""
store.py - The single database interface for Network Watch.

Owner: Member C

Responsibilities:
- Store captured network flows.
- Store destination IP enrichment information.
- Store DNS domain information.
- Store generated alerts.
- Retrieve information for the Streamlit dashboard.

All network traffic data comes from live packet capture.
No fake or random data is generated here.
"""

import json
import os
import sqlite3
import time

from contextlib import contextmanager

import pandas as pd


# --------------------------------------------------
# DATABASE CONFIGURATION
# --------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DB_PATH = os.environ.get("NETWATCH_DB") or os.path.join(BASE_DIR, "netwatch.db")



HOST_FIELDS = (
    "domain",
    "country",
    "country_code",
    "continent",
    "region",
    "city",
    "lat",
    "lon",
    "asn",
    "org",
    "isp",
    "connection_domain",
    "is_tracker",
    "category"
)



FLOW_FIELDS = (
    "window_start",
    "pid",
    "process",
    "proto",
    "dst_ip",
    "dst_port",
    "bytes_up",
    "bytes_down",
    "packets"
)


# --------------------------------------------------
# DATABASE SCHEMA
# --------------------------------------------------


SCHEMA = """

CREATE TABLE IF NOT EXISTS flows (
    window_start REAL,
    pid INTEGER,
    process TEXT,
    proto TEXT,
    dst_ip TEXT,
    dst_port INTEGER,
    bytes_up INTEGER,
    bytes_down INTEGER,
    packets INTEGER
);

CREATE INDEX IF NOT EXISTS idx_flows_time
ON flows(window_start);

CREATE TABLE IF NOT EXISTS hosts (
    ip TEXT PRIMARY KEY,
    first_seen REAL,
    domain TEXT,
    country TEXT,
    country_code TEXT,
    continent TEXT,
    region TEXT,
    city TEXT,
    lat REAL,
    lon REAL,
    asn INTEGER,
    org TEXT,
    isp TEXT,
    connection_domain TEXT,
    is_tracker INTEGER,
    category TEXT
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    process TEXT,
    severity TEXT,
    kind TEXT,
    message TEXT,
    risk INTEGER,
    destination TEXT,
    domain TEXT,
    bytes INTEGER,
    first_seen REAL,
    last_seen REAL,
    count INTEGER DEFAULT 1,
    evidence TEXT,
    dedupe_key TEXT
);

CREATE INDEX IF NOT EXISTS idx_alerts_time
ON alerts(ts);

CREATE TABLE IF NOT EXISTS dns_queries (
    ts REAL,
    domain TEXT
);

CREATE INDEX IF NOT EXISTS idx_dns_queries_time
ON dns_queries(ts);

CREATE TABLE IF NOT EXISTS usage_hourly (
    hour_start INTEGER,
    process TEXT,
    bytes_up INTEGER,
    bytes_down INTEGER,
    tracker_bytes INTEGER,
    PRIMARY KEY (hour_start, process)
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated REAL
);

"""



# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

@contextmanager
def _db():
    """
    Opens a SQLite database connection.

    WAL mode allows the backend to write while
    Streamlit reads from the database.
    """

    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    con = sqlite3.connect(
        DB_PATH,
        timeout=10
    )

    try:

        con.execute("PRAGMA journal_mode=WAL")

        yield con

        con.commit()

    finally:

        con.close()


# --------------------------------------------------
# INITIALIZE DATABASE
# --------------------------------------------------


def init_db():
    """
    Creates tables and adds missing enrichment
    columns to an existing database.

    Existing traffic and alerts are preserved.
    """

    with _db() as con:

        con.executescript(SCHEMA)
        created_at = time.time()
        con.execute(
            """
            INSERT OR IGNORE INTO meta (key, value, updated)
            VALUES ('database_created_at', ?, ?)
            """,
            (str(created_at), created_at)
        )

        existing_columns = {
            row[1]
            for row in con.execute(
                "PRAGMA table_info(hosts)"
            ).fetchall()
        }

        new_columns = {
            "country_code": "TEXT",
            "continent": "TEXT",
            "region": "TEXT",
            "isp": "TEXT",
            "connection_domain": "TEXT",
            "first_seen": "REAL",
        }

        for column, data_type in new_columns.items():

            if column not in existing_columns:

                con.execute(
                    f"ALTER TABLE hosts ADD COLUMN "
                    f"{column} {data_type}"
                )

        alert_columns = {
            row[1]
            for row in con.execute(
                "PRAGMA table_info(alerts)"
            ).fetchall()
        }
        new_alert_columns = {
            "risk": "INTEGER",
            "destination": "TEXT",
            "domain": "TEXT",
            "bytes": "INTEGER",
            "first_seen": "REAL",
            "last_seen": "REAL",
            "count": "INTEGER DEFAULT 1",
            "evidence": "TEXT",
            "dedupe_key": "TEXT",
        }
        for column, data_type in new_alert_columns.items():
            if column not in alert_columns:
                con.execute(
                    f"ALTER TABLE alerts ADD COLUMN "
                    f"{column} {data_type}"
                )
        con.execute(
            """
            UPDATE alerts
            SET first_seen = COALESCE(first_seen, ts),
                last_seen = COALESCE(last_seen, ts),
                count = COALESCE(count, 1)
            """
        )
        con.execute(
            """
            UPDATE hosts
            SET first_seen = (
                SELECT MIN(flows.window_start)
                FROM flows
                WHERE flows.dst_ip = hosts.ip
            )
            WHERE first_seen IS NULL
              AND EXISTS (SELECT 1 FROM flows WHERE flows.dst_ip = hosts.ip)
            """
        )
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_alerts_dedupe_last_seen "
            "ON alerts(dedupe_key, last_seen)"
        )

    print("[store] Database initialized.")



# --------------------------------------------------
# WRITERS
# --------------------------------------------------

def insert_flows(rows):
    """
    Inserts captured network flow records.

    rows:
        List of dictionaries containing FLOW_FIELDS.
    """

    if not rows:
        return

    columns = ",".join(FLOW_FIELDS)

    placeholders = ",".join(
        ":" + column
        for column in FLOW_FIELDS
    )

    query = (
        f"INSERT INTO flows ({columns}) "
        f"VALUES ({placeholders})"
    )

    first_seen_by_ip = {}
    for row in rows:
        ip = row.get("dst_ip")
        window_start = row.get("window_start")
        if ip and window_start is not None:
            first_seen_by_ip[ip] = min(
                window_start, first_seen_by_ip.get(ip, window_start)
            )

    with _db() as con:

        con.executemany(
            query,
            rows
        )
        host_rows = [
            (ip, first_seen)
            for ip, first_seen in first_seen_by_ip.items()
        ]
        con.executemany(
            "INSERT OR IGNORE INTO hosts (ip, first_seen) VALUES (?, ?)",
            host_rows
        )
        con.executemany(
            """
            UPDATE hosts
            SET first_seen = ?
            WHERE ip = ? AND first_seen IS NULL
            """,
            [(first_seen, ip) for ip, first_seen in first_seen_by_ip.items()]
        )


def set_domain(ip, domain):
    """
    Stores a DNS domain associated with an IP.

    If the domain changes, the old tracker
    classification is invalidated.
    """

    with _db() as con:

        con.execute(
            """
            INSERT INTO hosts (ip, domain)

            VALUES (?, ?)

            ON CONFLICT(ip) DO UPDATE SET

                is_tracker = CASE

                    WHEN hosts.domain IS NOT excluded.domain
                    THEN NULL

                    ELSE hosts.is_tracker

                END,

                category = CASE

                    WHEN hosts.domain IS NOT excluded.domain
                    THEN NULL

                    ELSE hosts.category

                END,

                domain = excluded.domain
            """,
            (ip, domain)
        )


def upsert_host(row):
    """
    Inserts or updates destination host information.

    row:
        Dictionary containing an IP and optional
        HOST_FIELDS.

    None values do not overwrite existing values.
    """

    fields = [
        field
        for field in HOST_FIELDS
        if field in row
    ]

    if not fields:
        return

    columns = ",".join(
        ["ip"] + fields
    )

    placeholders = ",".join(
        "?" for _ in range(len(fields) + 1)
    )

    updates = ",".join(
        f"{field} = COALESCE(excluded.{field}, hosts.{field})"
        for field in fields
    )

    query = f"""
        INSERT INTO hosts ({columns})

        VALUES ({placeholders})

        ON CONFLICT(ip) DO UPDATE SET

        {updates}
    """

    with _db() as con:

        con.execute(
            query,
            [row["ip"]] + [
                row[field]
                for field in fields
            ]
        )


def add_alert(process, severity, kind, message, *, risk=None, destination=None,
              domain=None, bytes=None, evidence=None, dedupe_key=None, cooldown=0,
              bytes_sent=None, cooldown_seconds=None):
    """
    Stores an alert with optional risk evidence and deduplication metadata.

    bytes_sent and cooldown_seconds remain accepted for older callers.
    """

    byte_count = bytes if bytes is not None else bytes_sent
    cooldown = cooldown if cooldown_seconds is None else cooldown_seconds
    if evidence is None:
        evidence_json = None
    elif isinstance(evidence, str):
        try:
            json.loads(evidence)
        except json.JSONDecodeError as error:
            raise ValueError("evidence must be valid JSON") from error
        evidence_json = evidence
    else:
        evidence_json = json.dumps(evidence, ensure_ascii=False)
    with _db() as con:
        now = time.time()
        if dedupe_key is not None and cooldown:
            recent = con.execute(
                """
                SELECT id, risk, bytes
                FROM alerts
                WHERE dedupe_key = ?
                  AND last_seen >= ?
                ORDER BY last_seen DESC
                LIMIT 1
                """,
                (str(dedupe_key), now - cooldown)
            ).fetchone()
            if recent:
                previous_bytes = recent[2]
                previous_risk = recent[1]
                if byte_count is not None:
                    byte_count = max(byte_count, previous_bytes or 0)
                elif previous_bytes is not None:
                    byte_count = previous_bytes
                if risk is not None:
                    risk = max(risk, previous_risk or 0)
                elif previous_risk is not None:
                    risk = previous_risk
                con.execute(
                    """
                    UPDATE alerts
                    SET last_seen = ?,
                        count = COALESCE(count, 1) + 1,
                        bytes = ?,
                        risk = ?,
                        message = ?,
                        evidence = ?,
                        destination = COALESCE(?, destination),
                        domain = COALESCE(?, domain)
                    WHERE id = ?
                    """,
                    (
                        now, byte_count, risk, message, evidence_json,
                        destination, domain, recent[0]
                    )
                )
                return recent[0]

        cur = con.execute(
            """
            INSERT INTO alerts
            (ts, process, severity, kind, message, risk, destination, domain, bytes,
             first_seen, last_seen, count, evidence, dedupe_key)

            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                now,
                process,
                severity,
                kind,
                message,
                risk,
                destination,
                domain,
                byte_count,
                now,
                now,
                evidence_json,
                str(dedupe_key) if dedupe_key is not None else None
            )
        )
        return cur.lastrowid


# --------------------------------------------------
# READERS
# --------------------------------------------------


def get_pending_ips():
    """
    Returns destination IPs that need enrichment.

    Also retries old records marked as '??' so that
    previously unknown destinations can be resolved.
    """

    with _db() as con:

        cur = con.execute(
            """
            SELECT DISTINCT f.dst_ip

            FROM flows f

            LEFT JOIN hosts h
            ON h.ip = f.dst_ip

            WHERE h.ip IS NULL

               OR h.country IS NULL

               OR h.country = '??'

               OR (
                    h.domain IS NOT NULL
                    AND h.is_tracker IS NULL
               )
            """
        )

        return [
            row[0]
            for row in cur.fetchall()
        ]



def get_flows(since_seconds=300):
    """
    Returns recent flows with all available
    destination enrichment fields.
    """

    cutoff = time.time() - since_seconds

    query = """
        SELECT

            f.*,

            h.domain,
            h.country,
            h.country_code,
            h.continent,
            h.region,
            h.city,
            h.lat,
            h.lon,
            h.asn,
            h.org,
            h.isp,
            h.connection_domain,
            h.is_tracker,
            h.category,
            h.first_seen

        FROM flows f

        LEFT JOIN hosts h
        ON h.ip = f.dst_ip

        WHERE f.window_start >= ?

        ORDER BY f.window_start DESC
    """

    with _db() as con:

        return pd.read_sql_query(
            query,
            con,
            params=(cutoff,)
        )


def get_flows_between(start_ts, end_ts):
    """Returns joined flow records whose window starts within the timestamp range."""
    query = """
        SELECT
            f.*,
            h.domain,
            h.country,
            h.country_code,
            h.continent,
            h.region,
            h.city,
            h.lat,
            h.lon,
            h.asn,
            h.org,
            h.isp,
            h.connection_domain,
            h.is_tracker,
            h.category,
            h.first_seen
        FROM flows f
        LEFT JOIN hosts h ON h.ip = f.dst_ip
        WHERE f.window_start >= ? AND f.window_start < ?
        ORDER BY f.window_start DESC
    """
    with _db() as con:
        return pd.read_sql_query(query, con, params=(start_ts, end_ts))


def get_traffic_series(since_seconds, bucket_seconds, end_ts=None):
    """Aggregates traffic into time buckets in SQLite instead of loading each flow."""
    if bucket_seconds <= 0:
        raise ValueError("bucket_seconds must be greater than zero")
    end_ts = time.time() if end_ts is None else float(end_ts)
    cutoff = end_ts - float(since_seconds)
    query = """
        SELECT
            CAST(f.window_start / ? AS INTEGER) * ? AS bucket,
            COALESCE(SUM(f.bytes_up), 0) AS bytes_up,
            COALESCE(SUM(f.bytes_down), 0) AS bytes_down,
            COALESCE(SUM(CASE WHEN h.is_tracker = 1
                THEN COALESCE(f.bytes_up, 0) + COALESCE(f.bytes_down, 0)
                ELSE 0 END), 0) AS tracker_bytes,
            COALESCE(SUM(CASE WHEN h.is_tracker = 0
                THEN COALESCE(f.bytes_up, 0) + COALESCE(f.bytes_down, 0)
                ELSE 0 END), 0) AS normal_bytes,
            COALESCE(SUM(CASE WHEN h.is_tracker IS NULL
                THEN COALESCE(f.bytes_up, 0) + COALESCE(f.bytes_down, 0)
                ELSE 0 END), 0) AS unclassified_bytes
        FROM flows f
        LEFT JOIN hosts h ON h.ip = f.dst_ip
        WHERE f.window_start >= ? AND f.window_start < ?
        GROUP BY bucket
        ORDER BY bucket
    """
    with _db() as con:
        return pd.read_sql_query(
            query,
            con,
            params=(bucket_seconds, bucket_seconds, cutoff, end_ts)
        )


def get_hosts():
    """
    Returns all enriched destination hosts.
    """

    with _db() as con:

        return pd.read_sql_query(
            "SELECT * FROM hosts",
            con
        )


def get_first_seen(ip):
    """Returns the first recorded flow timestamp for a destination, or None."""
    with _db() as con:
        row = con.execute(
            "SELECT first_seen FROM hosts WHERE ip = ?",
            (ip,)
        ).fetchone()
    return row[0] if row else None


def count_new_hosts(since_seconds):
    """Counts destination hosts first observed within the requested interval."""
    cutoff = time.time() - since_seconds
    with _db() as con:
        row = con.execute(
            "SELECT COUNT(*) FROM hosts WHERE first_seen >= ?",
            (cutoff,)
        ).fetchone()
    return int(row[0])


def get_host_domain(ip):
    """
    Returns the previously recorded domain
    associated with an IP address.

    Returns None if no domain is available.
    """

    with _db() as con:

        cur = con.execute(
            """
            SELECT domain

            FROM hosts

            WHERE ip = ?
            """,
            (ip,)
        )

        row = cur.fetchone()

    return row[0] if row else None


def get_alert(alert_id):
    """Returns one alert record as a DataFrame with all stored columns."""
    with _db() as con:
        return pd.read_sql_query(
            "SELECT * FROM alerts WHERE id = ?",
            con,
            params=(alert_id,)
        )


def get_alerts(limit=50, since=None, since_seconds=None):
    """
    Returns the most recent alerts, optionally filtered by a timestamp.

    since_seconds is kept for compatibility with existing dashboard pages.
    """

    if since is None and since_seconds is not None:
        since = time.time() - since_seconds
    with _db() as con:
        if since is not None:
            return pd.read_sql_query(
                """
                SELECT *

                FROM alerts

                WHERE ts >= ?

                ORDER BY ts DESC

                LIMIT ?
                """,
                con,
                params=(since, limit)
            )

        return pd.read_sql_query(
            """
            SELECT *

            FROM alerts

            ORDER BY ts DESC

            LIMIT ?
            """,
            con,
            params=(limit,)
        )


def add_dns_queries(rows):
    """Bulk-inserts DNS query rows supplied as (timestamp, domain) tuples."""
    if not rows:
        return
    with _db() as con:
        con.executemany(
            "INSERT INTO dns_queries (ts, domain) VALUES (?, ?)",
            rows
        )


def record_dns_query(domain, ts=None):
    """Records the observed domain from a DNS query packet."""
    if not domain:
        return
    add_dns_queries([(time.time() if ts is None else ts, str(domain))])


def get_dns_counts(since_seconds):
    """Returns (query count, unique-domain count) for the requested interval."""
    cutoff = time.time() - since_seconds
    with _db() as con:
        row = con.execute(
            """
            SELECT COUNT(*), COUNT(DISTINCT domain)
            FROM dns_queries
            WHERE ts >= ?
            """,
            (cutoff,)
        ).fetchone()
    return int(row[0]), int(row[1])


def get_dns_queries(since_seconds=3600):
    """Returns DNS query records from the requested recent time window."""
    cutoff = time.time() - since_seconds
    with _db() as con:
        return pd.read_sql_query(
            "SELECT ts, domain FROM dns_queries WHERE ts >= ? ORDER BY ts DESC",
            con,
            params=(cutoff,)
        )


def get_usage_hourly(since_hours=24 * 30):
    """Returns retained hourly traffic rollups for the requested period."""
    cutoff = int(time.time() - since_hours * 3600)
    with _db() as con:
        return pd.read_sql_query(
            """
            SELECT hour_start, process, bytes_up, bytes_down, tracker_bytes
            FROM usage_hourly
            WHERE hour_start >= ?
            ORDER BY hour_start
            """,
            con,
            params=(cutoff,)
        )


def get_new_destinations(since_seconds=3600):
    """Returns destinations whose persistent first-seen timestamp is in the window."""
    cutoff = time.time() - since_seconds
    with _db() as con:
        return pd.read_sql_query(
            """
            SELECT ip AS dst_ip, first_seen
            FROM hosts
            WHERE first_seen >= ?
            ORDER BY first_seen DESC
            """,
            con,
            params=(cutoff,)
        )


def has_seen_destination(ip, before_ts):
    """Checks whether a destination appeared before the supplied flow window."""
    with _db() as con:
        return con.execute(
            """
            SELECT 1
            FROM flows
            WHERE dst_ip = ? AND window_start < ?
            LIMIT 1
            """,
            (ip, before_ts)
        ).fetchone() is not None


def set_meta(key, value):
    """Stores a small status value with its update timestamp."""
    with _db() as con:
        con.execute(
            """
            INSERT INTO meta (key, value, updated)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated = excluded.updated
            """,
            (str(key), None if value is None else str(value), time.time())
        )


def get_meta(key, default=None):
    """Returns one stored status value, or the supplied default."""
    with _db() as con:
        row = con.execute(
            "SELECT value FROM meta WHERE key = ?",
            (key,)
        ).fetchone()
    return row[0] if row and row[0] is not None else default


def get_meta_all(prefix=""):
    """Returns status values whose keys begin with the requested prefix."""
    with _db() as con:
        rows = con.execute(
            """
            SELECT key, value
            FROM meta
            WHERE substr(key, 1, ?) = ?
            ORDER BY key
            """,
            (len(prefix), prefix)
        ).fetchall()
    return dict(rows)


def db_size_bytes():
    """Returns the combined on-disk size of the database and SQLite sidecars."""
    return sum(
        os.path.getsize(path)
        for path in (DB_PATH, DB_PATH + "-wal", DB_PATH + "-shm")
        if os.path.isfile(path)
    )


def database_size():
    """Compatibility alias for db_size_bytes()."""
    return db_size_bytes()


def prune_older_than(hours=None):
    """Rolls completed flow hours up, then deletes expired records."""
    if hours is None:
        hours = os.environ.get("NETWATCH_RETAIN_HOURS", "24")
    retention_hours = float(hours)
    if retention_hours < 0:
        raise ValueError("retention hours must not be negative")

    now = time.time()
    cutoff = now - retention_hours * 3600
    completed_hour = int(now // 3600) * 3600
    alert_days = float(os.environ.get("NETWATCH_ALERT_DAYS", "14"))
    if alert_days < 0:
        raise ValueError("NETWATCH_ALERT_DAYS must not be negative")

    with _db() as con:
        marker = con.execute(
            "SELECT value FROM meta WHERE key = 'usage_hourly_rolled_through'"
        ).fetchone()
        if marker:
            rollup_start = int(float(marker[0]))
        else:
            earliest = con.execute("SELECT MIN(window_start) FROM flows").fetchone()[0]
            rollup_start = int(float(earliest) // 3600) * 3600 if earliest is not None else completed_hour

        if rollup_start < completed_hour:
            con.execute(
                """
                INSERT INTO usage_hourly
                    (hour_start, process, bytes_up, bytes_down, tracker_bytes)
                SELECT
                    CAST(f.window_start / 3600 AS INTEGER) * 3600,
                    COALESCE(f.process, 'unknown'),
                    SUM(COALESCE(f.bytes_up, 0)),
                    SUM(COALESCE(f.bytes_down, 0)),
                    SUM(CASE WHEN h.is_tracker = 1
                        THEN COALESCE(f.bytes_up, 0) + COALESCE(f.bytes_down, 0)
                        ELSE 0 END)
                FROM flows f
                LEFT JOIN hosts h ON h.ip = f.dst_ip
                WHERE f.window_start >= ? AND f.window_start < ?
                GROUP BY CAST(f.window_start / 3600 AS INTEGER) * 3600,
                         COALESCE(f.process, 'unknown')
                ON CONFLICT(hour_start, process) DO UPDATE SET
                    bytes_up = usage_hourly.bytes_up + excluded.bytes_up,
                    bytes_down = usage_hourly.bytes_down + excluded.bytes_down,
                    tracker_bytes = usage_hourly.tracker_bytes + excluded.tracker_bytes
                """,
                (rollup_start, completed_hour)
            )
        con.execute(
            """
            INSERT INTO meta (key, value, updated)
            VALUES ('usage_hourly_rolled_through', ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated = excluded.updated
            """,
            (str(completed_hour), now)
        )

        deleted_flows = con.execute(
            "DELETE FROM flows WHERE window_start < ?", (cutoff,)
        ).rowcount
        deleted_dns = con.execute(
            "DELETE FROM dns_queries WHERE ts < ?", (cutoff,)
        ).rowcount
        deleted_hourly = con.execute(
            "DELETE FROM usage_hourly WHERE hour_start < ?",
            (int(now - 30 * 24 * 3600),)
        ).rowcount
        deleted_alerts = con.execute(
            "DELETE FROM alerts WHERE last_seen < ?",
            (now - alert_days * 24 * 3600,)
        ).rowcount

    with _db() as con:
        checkpoint = con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    if checkpoint and checkpoint[0]:
        print(f"[store] WAL checkpoint could not complete: {checkpoint}")

    return {
        "flows": deleted_flows,
        "dns_queries": deleted_dns,
        "usage_hourly": deleted_hourly,
        "alerts": deleted_alerts,
    }


def run_pruning_loop(every_seconds=600):
    """Prunes immediately, then repeats on the requested interval."""
    if every_seconds <= 0:
        raise ValueError("every_seconds must be greater than zero")
    while True:
        try:
            removed = prune_older_than()
            if any(removed.values()):
                print(f"[store] pruned expired records: {removed}")
        except Exception as error:
            print(f"[store] pruning error: {error}")
        time.sleep(every_seconds)
