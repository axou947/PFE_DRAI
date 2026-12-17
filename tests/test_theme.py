import json
from pathlib import Path

import plotly.graph_objects as go

from pfe_drai.config import load_settings
from pfe_drai.theme import DARK, LIGHT, css, get_theme, regime_colors, style_figure


def _luminance(hex_color: str) -> float:
    rgb = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_get_theme_and_css():
    assert get_theme(True) is DARK and get_theme(False) is LIGHT
    assert DARK.page in css(DARK) and "invert" in css(DARK)
    assert "invert" not in css(LIGHT)  # the light theme only styles the app's own components


def test_dark_colors_read_on_the_dark_page():
    # The light palette is the validated one and stays as it is; the dark one must hold its own.
    base = load_settings()["regimes"]["colors"]
    colors = regime_colors(base, DARK)
    assert set(colors) == set(base)
    assert regime_colors(base, LIGHT) == base
    for regime, color in colors.items():
        assert _contrast(color, DARK.page) >= 3, regime
    for dim, color in DARK.dims.items():
        assert _contrast(color, DARK.page) >= 3, dim
    for state, color in DARK.states.items():
        assert _contrast(color, DARK.page) >= 3, state


def test_text_reads_on_both_pages():
    for theme in (LIGHT, DARK):
        assert _contrast(theme.text, theme.page) >= 7
        assert _contrast(theme.muted, theme.page) >= 4.5
        assert _contrast(theme.muted, theme.surface) >= 4.5


def test_style_figure_uses_the_theme():
    fig = style_figure(go.Figure(), DARK, 250)
    assert fig.layout.height == 250
    assert fig.layout.font.color == DARK.text
    assert fig.layout.paper_bgcolor == "rgba(0,0,0,0)"
    assert fig.layout.xaxis.gridcolor == DARK.grid


def test_every_language_has_the_dark_mode_label():
    for lang in ("en", "fr"):
        labels = json.loads((Path(__file__).resolve().parents[1] / "locales" / f"{lang}.json").read_text(encoding="utf-8"))
        assert labels["app.dark_mode"]


def test_bands_draw_the_same_shapes_as_add_vrect_in_one_update():
    # The regime timelines shade hundreds of spells on real data: one add_vrect per spell made each click take seconds.
    import time

    import pandas as pd
    import plotly.graph_objects as go

    from pfe_drai.theme import add_bands, band

    days = pd.date_range("2004-01-01", periods=21, freq="W")
    slow, fast = go.Figure(), go.Figure()
    for i in range(0, 20, 2):
        slow.add_vrect(x0=days[i], x1=days[i + 1], fillcolor="#d6453d", opacity=0.2, line_width=0, layer="below")
    slow.add_vrect(
        x0=days[0],
        x1=days[3],
        fillcolor="#3987e5",
        opacity=0.1,
        line_width=1,
        line_color="#3987e5",
        annotation_text="1",
        annotation_position="top left",
        annotation_font=dict(size=10),
    )
    add_bands(fast, (band(days[i], days[i + 1], "#d6453d", 0.2, layer="below") for i in range(0, 20, 2)))
    add_bands(
        fast, [band(days[0], days[3], "#3987e5", 0.1, line_width=1, line_color="#3987e5", label="1", label_font=dict(size=10))]
    )
    assert slow.layout.shapes == fast.layout.shapes
    assert slow.layout.annotations == fast.layout.annotations

    many = pd.date_range("1990-01-01", periods=1001, freq="D")
    fig = go.Figure()
    start = time.perf_counter()
    add_bands(fig, (band(many[i], many[i + 1], "#d6453d", 0.2) for i in range(0, 1000, 2)))
    assert len(fig.layout.shapes) == 500
    assert time.perf_counter() - start < 3  # add_vrect needs minutes for 500 bands
