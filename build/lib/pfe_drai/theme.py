"""Light and dark looks of the dashboard: palette, page CSS and the Plotly layout.

Streamlit fixes its own theme when the page loads, so the dark mode is a CSS layer over the light theme of
.streamlit/config.toml. Everything the app draws itself (charts, cards, chips) reads this palette.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Theme:
    name: str
    page: str  # page background
    surface: str  # sidebar, cards, inputs
    text: str
    muted: str
    grid: str
    border: str
    accent: str
    plotly: str  # Plotly template
    dims: dict  # stress / growth / inflation line colours
    regimes: dict  # overrides of the regime colours of settings.yaml that do not read on this background
    states: dict  # market stress states of the World map and their legend
    map_bg: str
    map_land: str
    map_border: str
    map_text: str
    map_neutral: str  # middle of the map scales


LIGHT = Theme(
    name="light",
    page="#fcfcfb",
    surface="#f3f2ef",
    text="#0b0b0b",
    muted="#52514e",
    grid="#e8e7e3",
    border="#d6d5d0",
    accent="#2a78d6",
    plotly="plotly_white",
    dims={"stress": "#2a78d6", "growth": "#eb6834", "inflation": "#1baf7a"},  # validated all-pairs trio
    regimes={},
    states={"calm": "#1baf7a", "elevated": "#eda100", "stress": "#d6453d", None: "#4a5363"},
    map_bg="#0d1117",
    map_land="#1c2330",
    map_border="#2d3646",
    map_text="#e6edf3",
    map_neutral="#2b3442",
)

DARK = Theme(
    name="dark",
    page="#0d0d0d",
    surface="#1a1a19",
    text="#f2f1ec",
    muted="#b4b3aa",
    grid="#2c2c2a",
    border="#383835",
    accent="#3987e5",
    plotly="plotly_dark",
    dims={"stress": "#3987e5", "growth": "#f0814f", "inflation": "#2ec98f"},
    regimes={"stress": "#9a8cf2"},  # the light theme's #4a3aa7 vanishes on a dark page
    states={"calm": "#2ec98f", "elevated": "#f2b51a", "stress": "#e66767", None: "#6b7689"},
    map_bg="#0d0d0d",
    map_land="#1c2330",
    map_border="#2d3646",
    map_text="#e6edf3",
    map_neutral="#2b3442",
)

THEMES = {"light": LIGHT, "dark": DARK}


def get_theme(dark: bool) -> Theme:
    return DARK if dark else LIGHT


def regime_colors(base: dict, theme: Theme) -> dict:
    """The regime colours of the settings, with this theme's replacements."""
    return {**base, **{r: c for r, c in theme.regimes.items() if r in base}}


def css(theme: Theme) -> str:
    """Page CSS: the app's own components in both themes, plus Streamlit's widgets in the dark one."""
    own = f"""
    .regime-card{{border-left:6px solid var(--c);background:{theme.surface};border-radius:6px;padding:14px 18px}}
    .regime-card .label{{color:{theme.muted};font-size:0.85rem;margin:0}}
    .regime-card .name{{font-size:1.7rem;font-weight:700;margin:2px 0}}
    .regime-card .desc{{color:{theme.muted};margin:0}}
    .chip{{display:inline-block;padding:1px 8px;border-radius:10px;border:1px solid {theme.border};font-size:0.8rem;margin-right:6px}}
    /* Vigie look: brand bar, weather card, region cards, KPI tiles; Streamlit metrics and tabs restyled to match. */
    .block-container{{padding-top:3.4rem}}
    .vg-brand{{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin:0 0 6px}}
    .vg-brand .left{{display:flex;align-items:center;gap:12px}}
    .vg-brand .mark{{width:42px;height:42px;border-radius:11px;background:{theme.accent};color:#fff;display:grid;
    place-items:center;font-weight:800;font-size:1.35rem}}
    .vg-brand .name{{font-size:1.75rem;font-weight:800;line-height:1.05;letter-spacing:-.01em}}
    .vg-brand .tag{{color:{theme.muted};font-size:.92rem}}
    .vg-pill{{display:inline-flex;align-items:center;gap:6px;padding:4px 11px;border-radius:999px;font-size:.82rem;
    border:1px solid {theme.border};background:{theme.surface};color:{theme.text};margin-left:6px;white-space:nowrap}}
    .vg-pill .dot{{width:8px;height:8px;border-radius:50%;background:var(--d)}}
    .vg-card{{background:{theme.surface};border:1px solid {theme.border};border-radius:14px;padding:18px 20px}}
    .vg-today{{border-left:6px solid var(--c);margin-bottom:12px}}
    .vg-today .kicker{{color:{theme.muted};font-size:.85rem;margin:0}}
    .vg-today .wx{{display:flex;align-items:center;gap:14px;margin:10px 0 2px}}
    .vg-today .icon{{font-size:3rem;line-height:1}}
    .vg-today .name{{font-size:2rem;font-weight:800;line-height:1.1}}
    .vg-today .reg{{color:{theme.muted};font-size:.9rem}}
    .vg-today .desc{{color:{theme.muted};margin:8px 0 0}}
    .vg-exp{{display:inline-block;font-size:.68rem;font-weight:700;letter-spacing:.04em;text-transform:uppercase;
    padding:2px 8px;border-radius:999px;background:rgba(237,161,0,.18);color:{theme.text};margin-left:8px;vertical-align:middle}}
    .vg-signal{{margin-top:14px;padding:11px 13px;border-radius:10px;background:rgba(27,175,122,.12)}}
    .vg-signal.on{{background:rgba(214,69,61,.13)}}
    .vg-signal .head{{font-weight:700}}
    .vg-signal.on .head{{color:#d6453d}}
    .vg-signal .sub{{font-size:.85rem;color:{theme.muted};margin-top:2px}}
    .vg-regions{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:6px 0 14px}}
    .vg-region{{border-left:5px solid var(--c);padding:14px 16px}}
    .vg-region .r{{font-size:.82rem;color:{theme.muted}}}
    .vg-region .w{{font-size:1.2rem;font-weight:750;margin:3px 0}}
    .vg-region .p{{font-size:.84rem;color:{theme.muted}}}
    .vg-region .a{{font-size:.82rem;margin-top:4px;color:{theme.muted}}}
    .vg-region .a.on{{color:#d6453d;font-weight:650}}
    .vg-kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:4px 0 10px}}
    .vg-kpi{{padding:13px 16px}}
    .vg-kpi .k{{color:{theme.muted};font-size:.82rem}}
    .vg-kpi .v{{font-size:1.6rem;font-weight:750;margin:2px 0;font-variant-numeric:tabular-nums}}
    .vg-kpi .s{{color:{theme.muted};font-size:.8rem}}
    [data-testid="stMetric"]{{background:{theme.surface};border:1px solid {theme.border};border-radius:12px;padding:12px 16px}}
    /* Long values and labels wrap instead of ending in "…" (regime names, indicator names). */
    [data-testid="stMetricValue"]{{font-size:1.9rem}}
    [data-testid="stMetricValue"] div,[data-testid="stMetricLabel"] div,[data-testid="stMetricLabel"] p{{white-space:normal;
    overflow:visible;text-overflow:clip}}
    [data-baseweb="tab-list"]{{gap:4px}}
    [data-baseweb="tab"] p{{font-weight:600;font-size:.95rem}}
    h2,h3{{letter-spacing:-.01em}}
    """
    if theme is not DARK:
        return f"<style>{own}</style>"
    t = theme
    dark = f"""
    :root{{color-scheme:dark}}
    .stApp,[data-testid="stAppViewContainer"],[data-testid="stHeader"],[data-testid="stBottom"]>div{{background:{t.page};color:{t.text}}}
    [data-testid="stSidebar"],[data-testid="stSidebar"]>div{{background:{t.surface}}}
    .stApp,.stApp p,.stApp li,.stApp label,.stApp span,.stApp h1,.stApp h2,.stApp h3,.stApp h4,.stApp h5,.stApp h6,
    .stApp [data-testid="stMarkdownContainer"],.stApp [data-testid="stWidgetLabel"] p{{color:{t.text}}}
    .stApp [data-testid="stCaptionContainer"],.stApp [data-testid="stCaptionContainer"] p,
    .stApp [data-testid="stMetricLabel"] *{{color:{t.muted}}}
    .stApp a{{color:{t.accent}}}
    .stApp hr{{border-color:{t.border}}}
    .stApp code{{background:{t.surface};color:{t.text}}}
    [data-testid="stMetricValue"]{{color:{t.text}}}
    [data-baseweb="tab-list"]{{background:transparent}}
    [data-baseweb="tab"]{{background:transparent}}
    [data-baseweb="tab"] p{{color:{t.muted}}}
    [data-baseweb="tab"][aria-selected="true"] p{{color:{t.text}}}
    [data-baseweb="tab-border"]{{background:{t.border}}}
    [data-baseweb="select"]>div,[data-baseweb="input"],[data-baseweb="base-input"],[data-baseweb="textarea"],
    [data-testid="stDateInputField"],[data-testid="stNumberInputContainer"]{{background:{t.page};border-color:{t.border};color:{t.text}}}
    [data-baseweb="input"] input,[data-baseweb="base-input"] input,[data-baseweb="select"] input,textarea{{color:{t.text};
    -webkit-text-fill-color:{t.text};background:transparent}}
    [data-testid="stSelectbox"] div:has(> input),[data-testid="stMultiSelect"] div:has(input),[data-testid="stDateInput"] div:has(> input),
    [data-testid="stNumberInput"] div:has(> input),[data-testid="stTextInput"] div:has(> input){{background:{t.page};border-color:{t.border};color:{t.text}}}
    [data-testid="stSelectbox"] div,[data-testid="stSelectbox"] input,[data-testid="stDateInput"] input,[data-testid="stNumberInput"] input,
    [data-testid="stTextInput"] input{{color:{t.text};-webkit-text-fill-color:{t.text}}}
    [role="listbox"],[role="listbox"] *,[data-testid="stSelectboxVirtualDropdown"],[data-testid="stSelectboxVirtualDropdown"] *{{background:{t.surface};color:{t.text}}}
    [data-testid="stSelectbox"] svg,[data-testid="stDateInput"] svg,[data-testid="stSelectbox"] button,[data-baseweb="select"] svg,[data-baseweb="popover"] svg{{fill:{t.muted}}}
    [data-baseweb="popover"],[data-baseweb="popover"]>div,[data-baseweb="menu"],[data-baseweb="calendar"],
    [data-baseweb="calendar"] *{{background:{t.surface};color:{t.text}}}
    [data-baseweb="menu"] li:hover,[role="option"]:hover,[aria-selected="true"][role="option"]{{background:{t.border}}}
    [data-testid="stExpander"],[data-testid="stExpander"] details{{background:transparent;border-color:{t.border}}}
    [data-testid="stExpander"] summary:hover{{background:{t.surface}}}
    [data-testid="stAlert"]{{background:{t.surface};border:1px solid {t.border}}}
    [data-testid="stAlertContainer"]{{background:{t.surface} !important}}
    /* Metric deltas keep Streamlit's light pill: its text must keep the pill's own green or red. */
    .stApp [data-testid="stMetricDelta"] p,.stApp [data-testid="stMetricDelta"] [data-testid="stMarkdownContainer"]{{color:inherit !important}}
    [data-testid="stAlert"] *{{color:{t.text}}}
    .stButton button,.stDownloadButton button,[data-testid^="stBaseButton-secondary"]{{background:{t.surface};color:{t.text};border-color:{t.border}}}
    .stButton button:hover,.stDownloadButton button:hover{{border-color:{t.accent};color:{t.accent}}}
    button[data-variant="segmented_control"],button[data-variant="pills"]{{background:{t.page};color:{t.text};border-color:{t.border}}}
    button[data-variant="segmented_control"][aria-checked="true"],button[data-variant="pills"][aria-checked="true"]{{background:rgba(57,135,229,.22);color:{t.accent};border-color:{t.accent}}}
    [data-testid="stRadio"] [data-baseweb="radio"]>div:first-child{{background:{t.page};border-color:{t.muted}}}
    [data-testid="stCheckbox"] [data-baseweb="checkbox"]>div:first-child{{border-color:{t.muted}}}
    [data-testid="stSlider"] [data-testid="stTickBarMin"],[data-testid="stSlider"] [data-testid="stTickBarMax"]{{color:{t.muted}}}
    [data-testid="stSlider"] [data-baseweb="slider"]>div>div:first-child{{background:{t.border}}}
    [data-testid="stTooltipContent"],[data-baseweb="tooltip"] *{{background:{t.surface};color:{t.text}}}
    /* The tables are canvases that keep Streamlit's light theme: invert them, keeping the hues. */
    [data-testid="stDataFrame"]{{filter:invert(1) hue-rotate(180deg)}}
    iframe{{color-scheme:dark}}
    {own}
    """
    return f"<style>{dark}</style>"


def style_figure(fig, theme: Theme, height: int = 320, **kw):
    """Layout shared by the charts: this theme's template, a transparent page-coloured canvas, readable text and grid."""
    fig.update_layout(
        template=theme.plotly,
        height=height,
        margin=dict(l=10, r=10, t=30, b=10),
        font=dict(color=theme.text, size=13),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=-0.15, font=dict(color=theme.text)),
        hoverlabel=dict(font_size=13),
        **kw,
    )
    fig.update_xaxes(gridcolor=theme.grid, zeroline=False, linecolor=theme.grid, tickfont=dict(color=theme.muted))
    fig.update_yaxes(gridcolor=theme.grid, zeroline=False, linecolor=theme.grid, tickfont=dict(color=theme.muted))
    return fig


def band(
    x0,
    x1,
    fillcolor: str,
    opacity: float,
    line_width: float = 0,
    line_color: str | None = None,
    layer: str | None = None,
    label: str | None = None,
    label_font: dict | None = None,
) -> dict:
    """One shaded vertical band (what `fig.add_vrect` draws), to hand to `add_bands` with the others."""
    shape = dict(
        type="rect",
        xref="x",
        yref="y domain",
        x0=x0,
        x1=x1,
        y0=0,
        y1=1,
        fillcolor=fillcolor,
        opacity=opacity,
        line=dict(width=line_width, color=line_color),
    )
    if layer:
        shape["layer"] = layer
    return {"shape": shape, "label": label, "font": label_font}


def add_bands(fig, bands) -> None:
    """Add every band in one layout update.

    `fig.add_vrect` copies and re-validates all the shapes already on the figure at each call, so a loop of them costs
    the square of their number: on 20 years of real data the regime timeline alone has hundreds of bands, which made
    each click of the app wait for seconds. One update validates each band once.
    """
    bands = list(bands)
    if not bands:
        return
    shapes = [*fig.layout.shapes, *(b["shape"] for b in bands)]
    labels = [
        dict(
            x=b["shape"]["x0"],
            xref="x",
            y=1,
            yref="y domain",
            text=b["label"],
            showarrow=False,
            xanchor="left",
            yanchor="top",
            font=b["font"] or {},
        )
        for b in bands
        if b["label"]
    ]
    fig.update_layout(shapes=shapes, annotations=[*fig.layout.annotations, *labels] if labels else fig.layout.annotations)
