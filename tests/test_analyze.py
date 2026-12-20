import json
import time

import pandas as pd
import pytest

import analyze
import store


class _MemoryStore:
    def __init__(self, flows):
        self.flows = flows
        self.meta = {}
        self.alerts = []
        self._by_key = {}
        self.first_seen = {}

    def get_flows(self, since_seconds):
        _ = since_seconds
        return self.flows

    def get_meta(self, key, default=None):
        return self.meta.get(key, default)

    def set_meta(self, key, value):
        self.meta[key] = None if value is None else str(value)

    def get_first_seen(self, ip):
        return self.first_seen.get(ip)

    def add_alert(self, process, severity, kind, message, **kwargs):
        now = time.time()
        key = kwargs.get("dedupe_key")
        cooldown = kwargs.get("cooldown", 0)
        existing = self._by_key.get(key)
        if existing and cooldown and existing["last_seen"] >= now - cooldown:
            existing["last_seen"] = now
            existing["count"] += 1
            existing["bytes"] = max(existing["bytes"], kwargs["bytes"])
            existing["risk"] = max(existing["risk"], kwargs["risk"])
            existing["message"] = message
            existing["evidence"] = kwargs["evidence"]
            return existing["id"]

        alert = {
            "id": len(self.alerts) + 1,
            "process": process,
            "severity": severity,
            "kind": kind,
            "message": message,
            "last_seen": now,
            "count": 1,
            **kwargs,
        }
        self.alerts.append(alert)
        if key is not None:
            self._by_key[key] = alert
        return alert["id"]


@pytest.fixture(autouse=True)
def clear_processed_flows():
    analyze._processed.clear()
    analyze._processed_order.clear()
    yield
    analyze._processed.clear()
    analyze._processed_order.clear()


def _flow(timestamp, **overrides):
    row = {
        "window_start": timestamp,
        "pid": 42,
        "process": "downloader.exe",
        "proto": "TCP",
        "dst_ip": "8.8.8.8",
        "dst_port": 443,
        "bytes_up": 0,
        "bytes_down": 0,
        "is_tracker": 0,
        "category": "Normal",
        "domain": "downloads.example",
        "first_seen": timestamp - 3600,
    }
    row.update(overrides)
    return row


def _patch_store(monkeypatch, flows):
    fake = _MemoryStore(pd.DataFrame(flows))
    monkeypatch.setattr(analyze.store, "get_flows", fake.get_flows)
    monkeypatch.setattr(analyze.store, "get_meta", fake.get_meta)
    monkeypatch.setattr(analyze.store, "set_meta", fake.set_meta)
    monkeypatch.setattr(analyze.store, "get_first_seen", fake.get_first_seen)
    monkeypatch.setattr(analyze.store, "add_alert", fake.add_alert)
    return fake


def test_idle_download_creates_one_high_alert_inside_cooldown(monkeypatch):
    now = time.time()
    fake = _patch_store(monkeypatch, [
        _flow(now - 2, bytes_down=6 * 1024 * 1024),
    ])
    monkeypatch.setattr(analyze, "idle_seconds", lambda: 300)

    analyze.analyze_flows()
    fake.flows = pd.DataFrame([
        _flow(time.time() - 1, bytes_down=6 * 1024 * 1024),
    ])
    analyze.analyze_flows()

    assert len(fake.alerts) == 1
    alert = fake.alerts[0]
    assert alert["kind"] == "Idle Transfer"
    assert alert["severity"] == "high"
    assert alert["risk"] >= 8
    assert alert["dedupe_key"] == "idle:downloader.exe"
    assert alert["cooldown"] == analyze.IDLE_TRANSFER_COOLDOWN_SECONDS
    assert alert["count"] == 2
    assert "downloaded" in alert["message"]
    evidence = json.loads(alert["evidence"])
    assert evidence["bytes_down_last_60s"] == 6 * 1024 * 1024
    assert evidence["risk_factors"]["idle"] is True


def test_upload_spike_uses_mature_per_app_baseline(monkeypatch):
    now = time.time()
    fake = _patch_store(monkeypatch, [
        _flow(now - 305, bytes_up=1000),
        _flow(now - 2, bytes_up=256 * 1024),
    ])
    monkeypatch.setattr(analyze, "idle_seconds", lambda: None)

    analyze.analyze_flows()

    assert len(fake.alerts) == 1
    alert = fake.alerts[0]
    assert alert["kind"] == "Upload Spike"
    assert alert["severity"] == "warn"
    assert alert["dedupe_key"] == "spike:downloader.exe"
    evidence = json.loads(alert["evidence"])
    assert evidence["history_seconds"] >= analyze.SPIKE_MIN_HISTORY_SECONDS
    assert evidence["upload_ratio"] >= analyze.SPIKE_FACTOR
    assert evidence["risk_factors"]["upload_ratio"] >= analyze.SPIKE_FACTOR


def test_large_and_tracker_upload_keep_existing_severities(monkeypatch):
    now = time.time()
    fake = _patch_store(monkeypatch, [
        _flow(
            now - 2,
            bytes_up=6 * 1024 * 1024,
            is_tracker=1,
            category="Advertising",
        ),
    ])
    monkeypatch.setattr(analyze, "idle_seconds", lambda: None)

    analyze.analyze_flows()

    severities = {alert["kind"]: alert["severity"] for alert in fake.alerts}
    assert severities["Large Upload"] == "high"
    assert severities["Tracker Upload"] == "warn"
    first_tracker = next(
        alert for alert in fake.alerts if alert["kind"] == "First Tracker Contact"
    )
    assert first_tracker["severity"] == "warn"


def test_tracker_rules_run_when_classification_arrives_without_replaying_flow(monkeypatch):
    now = time.time()
    flow = _flow(
        now - 2,
        bytes_up=600 * 1024,
        is_tracker=None,
        category=None,
    )
    fake = _patch_store(monkeypatch, [flow])
    monkeypatch.setattr(analyze, "idle_seconds", lambda: None)

    analyze.analyze_flows()
    flow["is_tracker"] = 1
    flow["category"] = "Advertising"
    fake.flows = pd.DataFrame([flow])
    analyze.analyze_flows()

    tracker_alerts = [
        alert for alert in fake.alerts
        if alert["kind"] in ("Tracker Upload", "First Tracker Contact")
    ]
    assert [alert["kind"] for alert in tracker_alerts] == [
        "Tracker Upload",
        "First Tracker Contact",
    ]
    assert not any(alert["kind"] == "Large Upload" for alert in fake.alerts)


def test_new_destination_alert_is_suppressed_during_warmup(monkeypatch):
    now = time.time()
    fake = _patch_store(monkeypatch, [
        _flow(
            now - 2,
            bytes_down=120 * 1024,
            first_seen=now - 60,
        ),
    ])
    monkeypatch.setattr(analyze, "idle_seconds", lambda: None)

    analyze.analyze_flows()

    assert fake.alerts == []
    warmup_until = float(fake.meta[analyze._WARMUP_UNTIL_META])
    assert warmup_until >= now + analyze.NEW_DESTINATION_WARMUP_SECONDS - 1


def test_new_destination_alert_uses_public_ip_and_recent_download(monkeypatch):
    now = time.time()
    fake = _patch_store(monkeypatch, [
        _flow(
            now - 2,
            bytes_down=120 * 1024,
            first_seen=now - 60,
        ),
    ])
    fake.meta["database_created_at"] = str(now - 1000)
    fake.meta[analyze._WARMUP_UNTIL_META] = str(now - 100)
    monkeypatch.setattr(analyze, "idle_seconds", lambda: None)

    analyze.analyze_flows()

    alert = next(
        item for item in fake.alerts if item["kind"] == "New Destination"
    )
    assert alert["severity"] == "info"
    assert alert["dedupe_key"] == "newdest:downloader.exe:8.8.8.8"
    assert json.loads(alert["evidence"])["bytes_down_since_first_seen"] == 120 * 1024


def test_new_destination_warmup_restarts_after_capture_gap(monkeypatch):
    now = time.time()
    fake = _patch_store(monkeypatch, [
        _flow(
            now - 2,
            bytes_down=120 * 1024,
            first_seen=now - 60,
        ),
    ])
    fake.meta["database_created_at"] = str(now - 1000)
    fake.meta[analyze._WARMUP_UNTIL_META] = str(now - 100)
    fake.meta["last_flush_ts"] = str(now - 120)
    fake.meta[analyze._LAST_FLUSH_SEEN_META] = str(now - 120)
    monkeypatch.setattr(analyze, "idle_seconds", lambda: None)

    analyze.analyze_flows()

    assert not any(item["kind"] == "New Destination" for item in fake.alerts)
    warmup_until = float(fake.meta[analyze._WARMUP_UNTIL_META])
    assert warmup_until >= now + analyze.NEW_DESTINATION_WARMUP_SECONDS - 1


def test_new_destination_rule_skips_lan_addresses(monkeypatch):
    now = time.time()
    fake = _patch_store(monkeypatch, [
        _flow(
            now - 2,
            dst_ip="192.168.1.20",
            bytes_down=120 * 1024,
            first_seen=now - 60,
        ),
    ])
    fake.meta["database_created_at"] = str(now - 1000)
    fake.meta[analyze._WARMUP_UNTIL_META] = str(now - 100)
    monkeypatch.setattr(analyze, "idle_seconds", lambda: None)

    analyze.analyze_flows()

    assert not any(item["kind"] == "New Destination" for item in fake.alerts)


def test_store_preserves_serialized_alert_evidence(monkeypatch, tmp_path):
    database = tmp_path / "alerts.db"
    monkeypatch.setattr(store, "DB_PATH", str(database))
    store.init_db()
    evidence = json.dumps({"bytes_up": 123, "threshold_bytes_up": 100})

    alert_id = store.add_alert(
        "sender.exe",
        "warn",
        "Upload Spike",
        "sender.exe uploaded 123 B.",
        risk=6,
        destination="8.8.8.8",
        domain="example.test",
        bytes=123,
        evidence=evidence,
        dedupe_key="spike:sender.exe",
        cooldown=600,
    )
    row = store.get_alert(alert_id).iloc[0]

    assert row["evidence"] == evidence
    assert json.loads(row["evidence"])["bytes_up"] == 123
