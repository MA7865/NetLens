import importlib

import plotly.graph_objects as go


def test_styled_chart_hoverlabel_has_accessible_contrast(monkeypatch):
    monkeypatch.delenv("NETWATCH_THEME", raising=False)
    theme = importlib.import_module("theme")
    theme.apply()

    import ui

    hoverlabel = ui.style(go.Figure()).layout.hoverlabel
    background = hoverlabel.bgcolor
    foreground = hoverlabel.font.color
    assert background == "#FAF8F3"
    assert foreground == "#1F1E1B"
    assert background != foreground

    def luminance(color):
        channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [
            channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
            for channel in channels
        ]
        return sum(
            weight * channel
            for weight, channel in zip((0.2126, 0.7152, 0.0722), linear)
        )

    lighter, darker = sorted(
        (luminance(background), luminance(foreground)), reverse=True
    )
    assert (lighter + 0.05) / (darker + 0.05) >= 4.5
