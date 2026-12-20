"""On-demand PDF reports for the live Analytics view."""
from datetime import datetime
from html.parser import HTMLParser
from io import BytesIO
import math
from xml.sax.saxutils import escape

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


_SEVERITY_COLORS = {
    "info": "#5798e5",
    "warn": "#f0aa45",
    "high": "#e25555",
}
_PROTOCOL_COLORS = {
    "TCP": "#5798e5",
    "UDP": "#2ea99c",
    "ICMP": "#f0aa45",
}


class _PlainText(HTMLParser):
    """Extracts text from the safe insight markup before inserting it in a PDF."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def _plain_text(value):
    parser = _PlainText()
    parser.feed(str(value))
    return "".join(parser.parts)


def _paragraph(value, style):
    return Paragraph(escape(_plain_text(value)), style)


def _size(value):
    if value is None:
        return "n/a"
    try:
        amount = float(value)
    except (TypeError, ValueError, OverflowError):
        return "n/a"
    if not math.isfinite(amount):
        return "n/a"
    for unit in ("B", "KB", "MB"):
        if amount < 1024:
            return f"{amount:.0f} {unit}" if unit == "B" else f"{amount:.1f} {unit}"
        amount /= 1024
    return f"{amount:.1f} GB"


def _table(rows, widths=None):
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#25334a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("LEADING", (0, 0), (-1, -1), 10),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#c5ccd6")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
            colors.white, colors.HexColor("#f1f4f8"),
        ]),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


def _protocol_chart(protocols):
    if not protocols:
        return None
    names = [str(row["name"]) for row in protocols]
    sizes = [float(row["bytes"]) for row in protocols]
    chart, axis = plt.subplots(figsize=(6.8, 2.5))
    axis.bar(
        names,
        sizes,
        color=[_PROTOCOL_COLORS.get(name, "#8793a7") for name in names],
    )
    axis.set_ylabel("Captured bytes")
    axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: _size(value)))
    axis.set_title("Observed protocol bytes")
    axis.grid(axis="y", alpha=0.2)
    chart.tight_layout()
    return chart


def _alert_chart(alerts):
    if not alerts:
        return None
    kinds = list(dict.fromkeys(str(row["kind"]) for row in alerts))
    severities = ("info", "warn", "high")
    angles = [index * 2 * 3.141592653589793 / max(len(kinds), 1) for index in range(len(kinds))]
    width = 2 * 3.141592653589793 / max(len(kinds), 1) / (len(severities) + 1)
    chart = plt.figure(figsize=(5.4, 3.5))
    axis = chart.add_subplot(111, projection="polar")
    for index, severity in enumerate(severities):
        counts = {
            str(row["kind"]): int(row["count"])
            for row in alerts if str(row["severity"]).lower() == severity
        }
        axis.bar(
            [angle + index * width for angle in angles],
            [counts.get(kind, 0) for kind in kinds],
            width=width,
            color=_SEVERITY_COLORS[severity],
            label=severity.title(),
            alpha=0.9,
        )
    axis.set_xticks(angles)
    axis.set_xticklabels(kinds, fontsize=7)
    axis.set_title("Recorded alert kinds by severity", pad=18)
    axis.legend(loc="upper right", bbox_to_anchor=(1.25, 1.15), fontsize=7)
    chart.tight_layout()
    return chart


def _chart_image(chart, width=6.5 * inch, height=2.6 * inch):
    if chart is None:
        return None
    image = BytesIO()
    try:
        chart.savefig(image, format="png", dpi=140, bbox_inches="tight")
    finally:
        plt.close(chart)
    image.seek(0)
    return Image(image, width=width, height=height)


def build_pdf(report):
    """Builds a PDF from the same Analytics snapshot currently displayed."""
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=0.55 * inch,
        leftMargin=0.55 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
        title="NetWatch Analytics Report",
        author="NetWatch",
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="ReportTitle",
        parent=styles["Title"],
        alignment=TA_CENTER,
        textColor=colors.HexColor("#25334a"),
        spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name="Section",
        parent=styles["Heading2"],
        textColor=colors.HexColor("#25334a"),
        spaceBefore=10,
        spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="Small",
        parent=styles["BodyText"],
        fontSize=8,
        leading=10,
    ))

    story = [
        _paragraph("NetWatch Analytics Report", styles["ReportTitle"]),
        _paragraph(
            "Generated from observed network traffic on "
            f"{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}",
            styles["Small"],
        ),
        _paragraph(
            f"Selected window: {report.get('window_name', 'n/a')} "
            f"({report.get('range_start', 'n/a')} to {report.get('range_end', 'n/a')})",
            styles["Small"],
        ),
        Spacer(1, 8),
    ]

    story.append(_paragraph("Insights", styles["Section"]))
    insights = report.get("insights") or ["No insight is available for this window."]
    for insight in insights:
        story.append(_paragraph(insight, styles["BodyText"]))
        story.append(Spacer(1, 3))

    story.append(_paragraph("Key performance indicators", styles["Section"]))
    kpi_rows = [["Measure", "Observed value"]] + [
        [escape(str(row["name"])), escape(str(row["value"]))]
        for row in report.get("kpis", [])
    ]
    story.append(_table(kpi_rows, [2.4 * inch, 4.6 * inch]))

    story.append(_paragraph("Protocol distribution", styles["Section"]))
    protocol_rows = [["Protocol", "Observed bytes"]] + [
        [escape(str(row["name"])), _size(row.get("bytes"))]
        for row in report.get("protocols", [])
    ]
    if len(protocol_rows) == 1:
        story.append(_paragraph("n/a, waiting for captured protocol data.", styles["BodyText"]))
    else:
        story.append(_table(protocol_rows, [2.4 * inch, 4.6 * inch]))
        chart = _chart_image(_protocol_chart(report.get("protocols", [])))
        if chart:
            story.extend([Spacer(1, 6), chart])

    story.append(_paragraph("Top risk destinations", styles["Section"]))
    risk_rows = [["Risk", "Destination", "Country / category", "Traffic", "Evidence"]]
    for row in report.get("risks", []):
        traffic = f"up {_size(row.get('bytes_up'))} / down {_size(row.get('bytes_down'))}"
        reason = ", ".join(row.get("reasons") or []) or "No additional evidence"
        risk_rows.append([
            escape(f"{row.get('risk', 'n/a')}/10"),
            escape(f"{row.get('destination', '')} ({row.get('ip', '')})"),
            escape(f"{row.get('country') or 'Unknown'} / {row.get('category') or 'Unclassified'}"),
            escape(traffic),
            escape(reason),
        ])
    if len(risk_rows) == 1:
        story.append(_paragraph("None detected in this window.", styles["BodyText"]))
    else:
        story.append(_table(risk_rows, [
            0.55 * inch, 1.65 * inch, 1.35 * inch, 1.4 * inch, 2.05 * inch,
        ]))

    story.append(_paragraph("Privacy score and application grades", styles["Section"]))
    privacy = report.get("privacy")
    if privacy:
        story.append(_paragraph(
            f"Overall privacy score: {privacy.get('score')} / 100 "
            f"(grade {privacy.get('grade')}).",
            styles["BodyText"],
        ))
        parts = privacy.get("parts") or {}
        story.append(_paragraph(
            "Tracker share: "
            f"{_percent(parts.get('tracker_share'))}; unencrypted HTTP: "
            f"{_percent(parts.get('unencrypted_share'))}; countries reached: "
            f"{parts.get('countries', 'n/a')}; unattributed share: "
            f"{_percent(parts.get('unattributed_share'))}.",
            styles["Small"],
        ))
    else:
        story.append(_paragraph(
            "n/a, waiting for classified traffic and destination data.",
            styles["BodyText"],
        ))
    app_rows = [["Application", "Score", "Grade", "Tracker share", "Port 443", "Destinations"]]
    for row in report.get("app_privacy", []):
        app_rows.append([
            escape(str(row.get("process", ""))),
            escape(_score(row.get("score"))),
            escape(str(row.get("grade", "n/a"))),
            escape(_percent(row.get("tracker_share"))),
            escape(_percent(row.get("encrypted_share"))),
            escape(str(row.get("destinations", "n/a"))),
        ])
    if len(app_rows) == 1:
        story.append(_paragraph("n/a, waiting for applications with enough observed traffic.", styles["BodyText"]))
    else:
        story.append(_table(app_rows, [
            2.1 * inch, 0.65 * inch, 0.55 * inch, 1.05 * inch, 0.9 * inch, 1.3 * inch,
        ]))
        excluded = sum(
            float(row.get("unclassified_bytes") or 0)
            for row in report.get("app_privacy", [])
        )
        story.append(_paragraph(
            f"Unclassified bytes excluded from per-application tracker-share scoring: {_size(excluded)}.",
            styles["Small"],
        ))

    story.append(_paragraph("Alert summary", styles["Section"]))
    alert_rows = [["Alert kind", "Severity", "Count"]] + [
        [
            escape(str(row["kind"])),
            escape(str(row["severity"]).title()),
            str(int(row["count"])),
        ] for row in report.get("alerts", [])
    ]
    if len(alert_rows) == 1:
        story.append(_paragraph("None detected in this window.", styles["BodyText"]))
    else:
        story.append(_table(alert_rows, [3.2 * inch, 2.1 * inch, 1.1 * inch]))
        chart = _chart_image(_alert_chart(report.get("alerts", [])), width=5.1 * inch, height=3.2 * inch)
        if chart:
            story.extend([Spacer(1, 6), chart])
    story.append(_paragraph(
        f"Alerts in selected window: {int(report.get('alert_total', 0))}.",
        styles["Small"],
    ))

    story.append(_paragraph("Limits", styles["Section"]))
    story.append(_paragraph(report.get("limits", ""), styles["Small"]))
    document.build(story)
    return buffer.getvalue()


def _percent(value):
    if value is None:
        return "n/a"
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return "n/a"
    return f"{100 * numeric:.1f}%" if math.isfinite(numeric) else "n/a"


def _score(value):
    if value is None:
        return "n/a"
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return "n/a"
    return f"{numeric:.1f}/100" if math.isfinite(numeric) else "n/a"
