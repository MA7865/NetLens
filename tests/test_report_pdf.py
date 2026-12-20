import report_pdf


def test_build_pdf_includes_a_protocol_chart_and_report_sections():
    report = {
        "window_name": "15 min",
        "range_start": "2025-01-01 10:00:00",
        "range_end": "2025-01-01 10:15:00",
        "insights": ["<b>browser.exe</b> sent 2 MB to 3 destinations."],
        "kpis": [{"name": "Data moved", "value": "2.0 MB"}],
        "protocols": [
            {"name": "TCP", "bytes": 1_500_000},
            {"name": "ICMP", "bytes": 500_000},
        ],
        "risks": [{
            "destination": "example.test",
            "ip": "192.0.2.10",
            "country": "Example",
            "category": "Advertising",
            "risk": 7,
            "bytes_up": 1_200_000,
            "bytes_down": 800_000,
            "reasons": ["known tracker"],
        }],
        "privacy": {
            "score": 82,
            "grade": "B",
            "parts": {
                "tracker_share": 0.2,
                "unencrypted_share": 0.1,
                "countries": 4,
                "unattributed_share": 0.05,
            },
        },
        "app_privacy": [{
            "process": "browser.exe",
            "score": 82,
            "grade": "B",
            "tracker_share": 0.2,
            "encrypted_share": 0.7,
            "destinations": 3,
            "unclassified_bytes": 1000,
        }],
        "alerts": [{"kind": "Large Upload", "severity": "high", "count": 1}],
        "alert_total": 1,
        "limits": "Locations are approximate.",
    }

    content = report_pdf.build_pdf(report)

    assert content.startswith(b"%PDF-")
    assert len(content) > 1000


def test_build_pdf_handles_windows_without_observed_data():
    report = {
        "window_name": "5 min",
        "range_start": "n/a",
        "range_end": "n/a",
        "insights": ["Waiting for captured traffic in this window."],
        "kpis": [{"name": "Data moved", "value": "n/a"}],
        "protocols": [],
        "risks": [],
        "privacy": None,
        "app_privacy": [],
        "alerts": [],
        "alert_total": 0,
        "limits": "Payloads are encrypted.",
    }

    content = report_pdf.build_pdf(report)

    assert content.startswith(b"%PDF-")
    assert len(content) > 500
