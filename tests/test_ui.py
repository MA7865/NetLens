import ui


def test_risk_circle_uses_the_required_severity_colors():
    assert ui.BLUE in ui.risk_circle(3)
    assert ui.AMBER in ui.risk_circle(4)
    assert ui.RED in ui.risk_circle(7)
    assert "n/a" in ui.risk_circle(None)
