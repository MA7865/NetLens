import ui


def test_risk_cell_uses_the_redesign_risk_tokens():
    low = ui.risk_circle(3)
    high = ui.risk_circle(7)
    assert "#94A3B8" in low
    assert 'width:24px' in ui._CSS
    assert ui.AMBER in ui.risk_circle(4)
    assert ui.RED in high
    assert "color:#FFFFFF" in high
    assert "n/a" in ui.risk_circle(None)


def test_mono_escapes_text_for_html_cells():
    assert ui.mono("<1.2.3.4>") == (
        '<span class="nw-mono">&lt;1.2.3.4&gt;</span>'
    )
