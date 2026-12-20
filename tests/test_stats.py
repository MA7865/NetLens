import time

import pandas as pd

import stats


def _privacy_frame(tracker_bytes=0, normal_bytes=100, port=443, process="browser.exe"):
    rows = []
    if tracker_bytes:
        rows.append({
            "bytes_up": 0,
            "bytes_down": tracker_bytes,
            "is_tracker": 1,
            "dst_port": port,
            "process": process,
            "country_code": "US",
        })
    if normal_bytes:
        rows.append({
            "bytes_up": 0,
            "bytes_down": normal_bytes,
            "is_tracker": 0,
            "dst_port": port,
            "process": process,
            "country_code": "US",
        })
    return pd.DataFrame(rows)


def test_risk_score_uses_severity_and_evidence():
    assert stats.risk_score("info") == 3
    assert stats.risk_score("warn", is_tracker=True, upload_ratio=5.01, idle=True) == 8
    assert stats.risk_score("high", is_tracker=True, upload_ratio=6, idle=True) == 10
    assert stats.risk_score("warn", upload_ratio=5) == 5


def test_privacy_score_includes_formula_and_grade():
    result = stats.privacy_score(_privacy_frame(tracker_bytes=25, normal_bytes=75))

    assert result["score"] == 90
    assert result["grade"] == "A"
    assert result["parts"]["tracker_share"] == 0.25
    assert result["parts"]["tracker_penalty"] == 10


def test_privacy_grade_boundaries():
    assert stats.privacy_grade(90) == "A"
    assert stats.privacy_grade(75) == "B"
    assert stats.privacy_grade(60) == "C"
    assert stats.privacy_grade(40) == "D"
    assert stats.privacy_grade(39.9) == "F"
    assert stats.privacy_grade(None) is None


def test_privacy_score_carries_grade_across_score_boundaries():
    cases = [
        (25, 75, 443, 0, "A"),
        (62.5, 37.5, 443, 0, "B"),
        (100, 0, 443, 0, "C"),
        (100, 0, 80, 1 / 3, "D"),
        (100, 0, 80, 1, "F"),
    ]
    for tracker_bytes, normal_bytes, port, unknown_share, grade in cases:
        rows = []
        total_bytes = tracker_bytes + normal_bytes
        if tracker_bytes:
            rows.append({
                "bytes_up": 0,
                "bytes_down": tracker_bytes,
                "is_tracker": 1,
                "dst_port": port,
                "process": "unknown" if unknown_share == 1 else "browser.exe",
                "country_code": "US",
            })
        if normal_bytes:
            rows.append({
                "bytes_up": 0,
                "bytes_down": normal_bytes,
                "is_tracker": 0,
                "dst_port": port,
                "process": "browser.exe",
                "country_code": "US",
            })
        if unknown_share not in (0, 1):
            rows.append({
                "bytes_up": 0,
                "bytes_down": total_bytes * unknown_share,
                "is_tracker": 1,
                "dst_port": port,
                "process": "unknown",
                "country_code": "US",
            })
            rows[0]["bytes_down"] = total_bytes * (1 - unknown_share)
        result = stats.privacy_score(pd.DataFrame(rows))
        assert result["grade"] == grade


def test_privacy_score_waits_for_tracker_classification():
    frame = _privacy_frame(tracker_bytes=50, normal_bytes=0)
    frame.loc[0, "is_tracker"] = None

    assert stats.privacy_score(frame) is None


def test_attribution_coverage_is_byte_weighted_and_none_without_bytes():
    frame = pd.DataFrame([
        {"bytes_up": 0, "bytes_down": 30, "process": "browser.exe"},
        {"bytes_up": 0, "bytes_down": 70, "process": "unknown"},
    ])

    assert stats.attribution_coverage(frame) == 30
    assert stats.attribution_coverage(pd.DataFrame()) is None


def test_known_zero_shares_are_not_reported_as_missing():
    frame = pd.DataFrame([{
        "bytes_up": 0,
        "bytes_down": 100,
        "process": "unknown",
        "dst_port": 80,
        "country_code": "CA",
        "is_tracker": 0,
    }])

    assert stats.attribution_coverage(frame) == 0
    assert stats.encrypted_share(frame) == 0
    assert stats.unencrypted_share(frame) == 1
    assert stats.domestic_share(frame, home_country="US") == 0
    assert stats.kpis(frame)["tracker_bytes"]["value"] == 0


def test_domestic_share_uses_known_non_lan_locations():
    frame = pd.DataFrame([
        {"bytes_up": 0, "bytes_down": 50, "country_code": "US"},
        {"bytes_up": 0, "bytes_down": 25, "country_code": "CA"},
        {"bytes_up": 0, "bytes_down": 25, "country_code": "LAN"},
    ])

    assert stats.domestic_share(frame, home_country="US") == 2 / 3


def test_tracker_category_share_is_of_all_observed_bytes():
    frame = pd.DataFrame([
        {"bytes_up": 0, "bytes_down": 20, "is_tracker": 1, "category": "Advertising"},
        {"bytes_up": 0, "bytes_down": 30, "is_tracker": 1, "category": "Telemetry"},
        {"bytes_up": 0, "bytes_down": 50, "is_tracker": 0, "category": "Normal"},
    ])

    result = stats.tracker_share_by_category(frame).set_index("category")
    assert result.loc["Advertising", "share"] == 0.2
    assert result.loc["Telemetry", "share"] == 0.3


def test_insights_escape_data_and_fall_back_to_alert_destination():
    flows = pd.DataFrame([{
        "process": "<script>",
        "dst_ip": "203.0.113.8",
        "domain": None,
        "bytes_up": 25,
        "bytes_down": 75,
        "is_tracker": None,
    }])
    alert = pd.DataFrame([{
        "destination": "<script>",
        "domain": None,
        "risk": 8,
        "severity": "high",
    }])

    home_lines = stats.insights(flows)
    alert_lines = stats.insights(flows, alerts=alert, page="alerts")

    assert any("&lt;script&gt;" in line for line in home_lines)
    assert any("&lt;script&gt;" in line for line in alert_lines)
    assert any("incomplete" in line for line in home_lines)
    assert not any("No known tracker traffic" in line for line in home_lines)

    no_destination = pd.DataFrame([
        {"process": "browser.exe", "bytes_up": 50, "bytes_down": 50, "is_tracker": 0},
        {"process": "browser.exe", "bytes_up": 50, "bytes_down": 50, "is_tracker": 0},
    ])
    missing_destination_lines = stats.insights(no_destination)
    assert any("destination data" in line for line in missing_destination_lines)
    assert not any("spanned 0 destinations" in line for line in missing_destination_lines)


def test_app_privacy_reports_unclassified_bytes_excluded():
    frame = pd.DataFrame([
        {
            "bytes_up": 0,
            "bytes_down": 10 * 1024,
            "is_tracker": 1,
            "dst_port": 443,
            "process": "browser.exe",
            "country_code": "US",
        },
        {
            "bytes_up": 0,
            "bytes_down": 10 * 1024,
            "is_tracker": 0,
            "dst_port": 443,
            "process": "browser.exe",
            "country_code": "US",
        },
        {
            "bytes_up": 0,
            "bytes_down": 10 * 1024,
            "is_tracker": None,
            "dst_port": 443,
            "process": "browser.exe",
            "country_code": "US",
        },
    ])

    result = stats.app_privacy(frame).iloc[0]
    assert result["unclassified_bytes"] == 10 * 1024
    assert result["parts"]["tracker_share"] == 0.5


def test_destination_risk_combines_flow_evidence_and_alert_risk():
    now = time.time()
    frame = pd.DataFrame([
        {
            "dst_ip": "203.0.113.10",
            "domain": "tracker.example",
            "country": "United States",
            "category": "Advertising",
            "is_tracker": 1,
            "dst_port": 80,
            "first_seen": now - 1800,
            "bytes_up": 1_100_000,
            "bytes_down": 200_000,
        },
        {
            "dst_ip": "203.0.113.20",
            "domain": None,
            "country": "United States",
            "category": "Normal",
            "is_tracker": 0,
            "dst_port": 443,
            "first_seen": now - 7200,
            "bytes_up": 100,
            "bytes_down": 400,
        },
    ])
    alerts = pd.DataFrame([
        {"destination": "203.0.113.10", "risk": 9},
    ])

    result = stats.destination_risk(frame, alerts)

    assert result["ip"].tolist() == ["203.0.113.10", "203.0.113.20"]
    assert result["risk"].tolist() == [9, 1]
    assert "known tracker (Advertising)" in result.iloc[0]["reasons"]
    assert "mostly upload (>1 MB)" in result.iloc[0]["reasons"]
    assert "recorded alert risk 9" in result.iloc[0]["reasons"]


def test_prep_uses_shared_service_mapping():
    frame = pd.DataFrame([
        {"proto": "UDP", "dst_port": 443, "bytes_up": 1, "bytes_down": 1},
        {"proto": "ICMP", "dst_port": 0, "bytes_up": 1, "bytes_down": 1},
        {"proto": "TCP", "dst_port": 8443, "bytes_up": 1, "bytes_down": 1},
    ])

    assert stats.prep(frame)["service"].tolist() == ["QUIC", "ICMP", "Other TCP"]


def test_upload_ratio_by_app_leaves_zero_download_ratio_unavailable():
    frame = pd.DataFrame([
        {"process": "sender.exe", "bytes_up": 30, "bytes_down": 10},
        {"process": "upload-only.exe", "bytes_up": 50, "bytes_down": 0},
    ])

    ratios = stats.upload_ratio_by_app(frame).set_index("process")
    assert ratios.loc["sender.exe", "upload_download_ratio"] == 3
    assert pd.isna(ratios.loc["upload-only.exe", "upload_download_ratio"])
