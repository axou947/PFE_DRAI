"""Static charts of the committee note, as SVG strings: the same drawing goes into the HTML page and the PDF.

No script and no external file: each function returns one `<svg>` element whose text uses the page's font. Marks
carry a `<title>` (a native tooltip in a browser); `for_pdf()` removes those and names the embedded font, because
fpdf2 draws the SVG itself. Coordinates are rounded to 0.1 so the same data always gives the same bytes.

Colours follow the app (settings `regimes.colors`, theme dimension colours); text stays in the text inks, and every
chart with two or more series has a legend.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Sequence

import pandas as pd

FONT = "Inter, 'Segoe UI', Arial, sans-serif"
TEXT = "#1d1d1b"
MUTED = "#6b6a66"
GRID = "#e8e7e3"
AXIS = "#bdbcb6"
ALARM = "#d6453d"
NEUTRAL = "#c9c8c2"
NEGATIVE = "#c0362f"
POSITIVE = "#2a78d6"

MONTHS = {
    "fr": ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
}


def _n(v: float) -> str:
    """A coordinate: one decimal, no '-0.0'."""
    s = f"{v:.1f}"
    return "0.0" if s == "-0.0" else s


def _e(text) -> str:
    return html.escape(str(text), quote=True)


def _svg(width: int, height: int, body: list[str], label: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="{_e(label)}" font-family="{FONT}" style="width:100%;height:auto">' + "".join(body) + "</svg>"
    )


def _text(x, y, s, size=10.5, anchor="start", color=MUTED, weight=None) -> str:
    w = f' font-weight="{weight}"' if weight else ""
    return f'<text x="{_n(x)}" y="{_n(y)}" font-size="{size}" text-anchor="{anchor}" fill="{color}"{w}>{_e(s)}</text>'


def _legend(items: Sequence[tuple[str, str]], x: float, y: float, kind: str = "square") -> list[str]:
    """One row of legend entries: a colour key then the name, in the text ink. Width estimated from the text."""
    out = []
    for name, color in items:
        if kind == "line":
            out.append(
                f'<line x1="{_n(x)}" x2="{_n(x + 14)}" y1="{_n(y - 3.5)}" y2="{_n(y - 3.5)}" '
                f'stroke="{color}" stroke-width="2.2"/>'
            )
            x += 19
        elif kind == "dash":
            out.append(
                f'<line x1="{_n(x)}" x2="{_n(x + 14)}" y1="{_n(y - 3.5)}" y2="{_n(y - 3.5)}" stroke="{color}" '
                'stroke-width="1.4" stroke-dasharray="4 3"/>'
            )
            x += 19
        else:
            out.append(f'<rect x="{_n(x)}" y="{_n(y - 8.5)}" width="10" height="10" rx="2" fill="{color}"/>')
            x += 15
        out.append(_text(x, y, name, 10.5, color=TEXT))
        x += 6.1 * len(name) + 16
    return out


def month_ticks(dates: Sequence[pd.Timestamp], lang: str, max_ticks: int = 7) -> list[tuple[int, str]]:
    """(position, label) at the first market day of each month, thinned to at most `max_ticks`."""
    ticks, last = [], None
    for i, d in enumerate(dates):
        key = (d.year, d.month)
        if key != last:
            if last is not None:
                ticks.append((i, d))
            last = key
    step = max(1, -(-len(ticks) // max_ticks))
    ticks = ticks[::step]
    return [(i, f"{MONTHS.get(lang, MONTHS['en'])[d.month - 1]} {d.strftime('%y')}") for i, d in ticks]


class _Frame:
    """A plot area on a market-day x axis (one step per published day: no gaps at weekends)."""

    def __init__(self, n: int, width: int, height: int, left: int, right: int, top: int, bottom: int, lo: float, hi: float):
        self.n, self.width, self.height = n, width, height
        self.left, self.right, self.top, self.bottom = left, right, top, bottom
        self.lo, self.hi = lo, hi

    def x(self, i: float) -> float:
        return self.left + (i / max(self.n - 1, 1)) * (self.width - self.left - self.right)

    def y(self, v: float) -> float:
        v = min(max(v, self.lo), self.hi)
        return self.top + (self.hi - v) / (self.hi - self.lo) * (self.height - self.top - self.bottom)

    @property
    def x0(self) -> float:
        return self.left

    @property
    def x1(self) -> float:
        return self.width - self.right

    @property
    def y0(self) -> float:
        return self.height - self.bottom

    def grid(self, values: Sequence[float], fmt: Callable[[float], str]) -> list[str]:
        out = []
        for v in values:
            out.append(f'<line x1="{_n(self.x0)}" x2="{_n(self.x1)}" y1="{_n(self.y(v))}" y2="{_n(self.y(v))}" stroke="{GRID}"/>')
            out.append(_text(self.x0 - 6, self.y(v) + 3.5, fmt(v), 10, "end"))
        return out

    def xaxis(self, dates: Sequence[pd.Timestamp], lang: str, max_ticks: int = 7) -> list[str]:
        out = [f'<line x1="{_n(self.x0)}" x2="{_n(self.x1)}" y1="{_n(self.y0)}" y2="{_n(self.y0)}" stroke="{AXIS}"/>']
        for i, label in month_ticks(dates, lang, max_ticks):
            out.append(
                f'<line x1="{_n(self.x(i))}" x2="{_n(self.x(i))}" y1="{_n(self.y0)}" y2="{_n(self.y0 + 4)}" stroke="{AXIS}"/>'
            )
            out.append(_text(self.x(i), self.y0 + 16, label, 10, "middle"))
        return out

    def path(self, values: Sequence[float]) -> str:
        """Polyline through the finite values; a gap (NaN) starts a new segment."""
        parts, pen = [], False
        for i, v in enumerate(values):
            if v is None or v != v:
                pen = False
                continue
            parts.append(f"{'L' if pen else 'M'}{_n(self.x(i))},{_n(self.y(v))}")
            pen = True
        return " ".join(parts)

    def runs(self, flags: Sequence) -> list[tuple[int, int, object]]:
        """Runs of equal non-empty values: (first index, last index, value)."""
        out, start = [], None
        for i, f in enumerate(list(flags) + [None]):
            if start is not None and (f != flags[start] if i < len(flags) else True):
                out.append((start, i - 1, flags[start]))
                start = None
            if i < len(flags) and f and start is None:
                start = i
        return out

    def band(self, a: int, b: int, color: str, opacity: float, top: float | None = None, bottom: float | None = None) -> str:
        """Shade market days a..b (each day is one step wide, centred on its tick)."""
        step = (self.x1 - self.x0) / max(self.n - 1, 1)
        x0 = max(self.x0, self.x(a) - step / 2)
        x1 = min(self.x1, self.x(b) + step / 2)
        y0 = self.top if top is None else top
        y1 = self.y0 if bottom is None else bottom
        return (
            f'<rect x="{_n(x0)}" y="{_n(y0)}" width="{_n(max(x1 - x0, 1.2))}" height="{_n(y1 - y0)}" '
            f'fill="{color}" fill-opacity="{opacity}"/>'
        )


def _pct(v: float) -> str:
    return f"{v * 100:.0f} %"


def _pct_en(v: float) -> str:
    return f"{v * 100:.0f}%"


def pct_axis(lang: str) -> Callable[[float], str]:
    return _pct if lang == "fr" else _pct_en


def _num(v: float, lang: str, digits: int = 1, sign: bool = False) -> str:
    s = f"{v:+.{digits}f}" if sign else f"{v:.{digits}f}"
    s = s.replace("-", "−")
    return s.replace(".", ",") if lang == "fr" else s


# ---------------------------------------------------------------- charts
def stacked_probabilities(
    dates: Sequence[pd.Timestamp], layers: Sequence[tuple[str, str, Sequence[float]]], lang: str, label: str
) -> str:
    """Regime probabilities stacked to 100 % at each market day, legend on top."""
    W, H = 760, 230
    f = _Frame(len(dates), W, H, 44, 10, 30, 26, 0.0, 1.0)
    body = _legend([(name, color) for name, color, _ in layers], f.x0, 14)
    body += f.grid([0, 0.25, 0.5, 0.75, 1], pct_axis(lang))
    base = [0.0] * len(dates)
    for name, color, values in layers:
        top = [b + (v if v == v else 0.0) for b, v in zip(base, values, strict=True)]
        upper = " ".join(f"{_n(f.x(i))},{_n(f.y(v))}" for i, v in enumerate(top))
        lower = " ".join(f"{_n(f.x(i))},{_n(f.y(v))}" for i, v in reversed(list(enumerate(base))))
        last = values[-1] if values[-1] == values[-1] else 0.0
        tip = f"{name} : {_pct(last)}" if lang == "fr" else f"{name}: {_pct_en(last)}"
        body.append(f'<polygon points="{upper} {lower}" fill="{color}" fill-opacity="0.85"><title>{_e(tip)}</title></polygon>')
        # 1 px surface line between layers keeps neighbouring colours apart.
        body.append(f'<path d="{f.path(top)}" fill="none" stroke="#ffffff" stroke-width="1"/>')
        base = top
    body += f.xaxis(dates, lang)
    return _svg(W, H, body, label)


def lines(
    dates: Sequence[pd.Timestamp],
    series: Sequence[dict],
    lang: str,
    label: str,
    lo: float,
    hi: float,
    ticks: Sequence[float],
    fmt: Callable[[float], str],
    bands: Sequence[tuple[int, int, str, float]] = (),
    hlines: Sequence[dict] = (),
    height: int = 220,
    legend: Sequence[tuple[str, str, str]] | None = None,
    end_value: Callable[[float], str] | None = None,
) -> str:
    """One or more lines on one shared axis. `series`: name, color, values, width (default 2), dash.
    `bands`: (first index, last index, colour, opacity) behind the lines; `hlines`: value, color, label, dash."""
    W = 760
    has_legend = legend is not None and len(legend) > 0
    top = 30 if has_legend else 12
    f = _Frame(len(dates), W, height, 44, 58 if end_value else 12, top, 26, lo, hi)
    body = []
    if has_legend:
        x = f.x0
        for name, color, kind in legend:
            body += _legend([(name, color)], x, 14, kind)
            x += 6.1 * len(name) + (35 if kind in ("line", "dash") else 31)
    for a, b, color, opacity in bands:
        body.append(f.band(a, b, color, opacity))
    body += f.grid(ticks, fmt)
    for h in hlines:
        dash = ' stroke-dasharray="5 4"' if h.get("dash", True) else ""
        y = f.y(h["value"])
        body.append(
            f'<line x1="{_n(f.x0)}" x2="{_n(f.x1)}" y1="{_n(y)}" y2="{_n(y)}" stroke="{h["color"]}" stroke-width="1.2"{dash}/>'
        )
        if h.get("label"):
            body.append(_text(f.x0 + 4, y - 4, h["label"], 9.5, color=TEXT))
    for s in series:
        dash = f' stroke-dasharray="{s["dash"]}"' if s.get("dash") else ""
        body.append(
            f'<path d="{f.path(s["values"])}" fill="none" stroke="{s["color"]}" stroke-width="{s.get("width", 2)}" '
            f'stroke-linejoin="round" stroke-linecap="round"{dash}/>'
        )
        finite = [(i, v) for i, v in enumerate(s["values"]) if v is not None and v == v]
        if finite:
            i, v = finite[-1]
            tip = f"{s['name']} · {dates[i].date().isoformat()} : {fmt(v)}"
            body.append(
                f'<circle cx="{_n(f.x(i))}" cy="{_n(f.y(v))}" r="3.6" fill="{s["color"]}" stroke="#ffffff" stroke-width="1.6">'
                f"<title>{_e(tip)}</title></circle>"
            )
            if end_value:
                body.append(_text(f.x(i) + 7, f.y(v) + 3.5, end_value(v), 10.5, color=TEXT, weight="600"))
    body += f.xaxis(dates, lang)
    return _svg(W, height, body, label)


def small_multiples(
    dates: Sequence[pd.Timestamp],
    panels: Sequence[dict],
    lang: str,
    label: str,
) -> str:
    """Side-by-side panels sharing the x axis, each with its own y range, threshold line and end value.
    A panel: name, color, values, threshold, threshold_label."""
    W, H, gap = 760, 200, 26
    pw = (W - gap * (len(panels) - 1)) / len(panels)
    body = []
    for k, p in enumerate(panels):
        vals = [v for v in p["values"] if v == v]
        lo = min(vals + [p["threshold"], 0.0])
        hi = max(vals + [p["threshold"], 0.0])
        pad = max((hi - lo) * 0.12, 0.15)
        lo, hi = lo - pad, hi + pad
        ox = k * (pw + gap)
        f = _Frame(len(dates), int(pw), H, 30, 44, 26, 24, lo, hi)
        g = [f'<g transform="translate({_n(ox)},0)">', _text(0, 13, p["name"], 11.5, color=TEXT, weight="600")]
        step = _nice_step(hi - lo)
        v = step * (lo // step + 1)
        while v < hi:
            g.append(f'<line x1="{_n(f.x0)}" x2="{_n(f.x1)}" y1="{_n(f.y(v))}" y2="{_n(f.y(v))}" stroke="{GRID}"/>')
            g.append(_text(f.x0 - 5, f.y(v) + 3.5, _num(v, lang, 1 if step < 1 else 0), 9.5, "end"))
            v += step
        g.append(
            f'<line x1="{_n(f.x0)}" x2="{_n(f.x1)}" y1="{_n(f.y(p["threshold"]))}" y2="{_n(f.y(p["threshold"]))}" '
            f'stroke="{TEXT}" stroke-width="1" stroke-dasharray="4 3"/>'
        )
        g.append(f'<path d="{f.path(p["values"])}" fill="none" stroke="{p["color"]}" stroke-width="2" stroke-linejoin="round"/>')
        last = [(i, x) for i, x in enumerate(p["values"]) if x == x]
        if last:
            i, x = last[-1]
            g.append(
                f'<circle cx="{_n(f.x(i))}" cy="{_n(f.y(x))}" r="3.4" fill="{p["color"]}" stroke="#ffffff" stroke-width="1.5"/>'
            )
            g.append(_text(f.x(i) + 6, f.y(x) + 3.5, _num(x, lang, 2, sign=True), 10, color=TEXT, weight="600"))
        g.append(f'<line x1="{_n(f.x0)}" x2="{_n(f.x1)}" y1="{_n(f.y0)}" y2="{_n(f.y0)}" stroke="{AXIS}"/>')
        for i, lab in month_ticks(dates, lang, 3):
            g.append(_text(f.x(i), f.y0 + 15, lab, 9.5, "middle"))
        g.append("</g>")
        body += g
    return _svg(W, H, body, label)


def _nice_step(span: float) -> float:
    for s in (0.1, 0.2, 0.25, 0.5, 1.0, 2.0, 2.5, 5.0, 10.0):
        if span / s <= 5:
            return s
    return 20.0


def bars(
    rows: Sequence[dict],
    lang: str,
    label: str,
    fmt: Callable[[float], str],
    label_width: int = 250,
    row_height: int = 22,
    groups: bool = False,
    note_width: int = 0,
) -> str:
    """Horizontal bars around zero, one row each: label, value, color, optional `note` (text after the value)
    and `title` (tooltip). A row with `group` set starts a group heading when `groups` is on."""
    W = 760
    items = []
    for r in rows:
        if groups and r.get("group"):
            items.append(("group", r))
        items.append(("bar", r))
    H = 12 + len(items) * row_height + 8
    vals = [r["value"] for r in rows] + [0.0]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    value_room = 70
    x0 = label_width + (value_room if lo < 0 else 8)
    x1 = W - (value_room + note_width if hi > 0 else 8 + note_width)
    scale = (x1 - x0) / span
    zero = x0 - lo * scale
    body = [f'<line x1="{_n(zero)}" x2="{_n(zero)}" y1="6" y2="{_n(H - 6)}" stroke="{AXIS}"/>']
    y = 12
    for kind, r in items:
        if kind == "group":
            body.append(_text(0, y + row_height * 0.68, r["group"], 10.5, color=TEXT, weight="600"))
            y += row_height
            continue
        v = r["value"]
        bar_h = row_height * 0.58
        top = y + (row_height - bar_h) / 2
        x_start, x_end = (zero, zero + v * scale) if v >= 0 else (zero + v * scale, zero)
        width = max(x_end - x_start, 1.0)
        title = f"<title>{_e(r['title'])}</title>" if r.get("title") else ""
        body.append(
            f'<rect x="{_n(x_start)}" y="{_n(top)}" width="{_n(width)}" height="{_n(bar_h)}" rx="2" '
            f'fill="{r["color"]}">{title}</rect>'
        )
        weight = "600" if r.get("bold") else None
        body.append(
            _text((14 if groups else 0), y + row_height * 0.68, _clip(r["label"], label_width), 10.5, color=TEXT, weight=weight)
        )
        text = fmt(v)
        if v >= 0:
            body.append(_text(x_end + 5, y + row_height * 0.68, text, 10.5, color=TEXT, weight=weight))
        else:
            body.append(_text(x_start - 5, y + row_height * 0.68, text, 10.5, "end", color=TEXT, weight=weight))
        if r.get("note"):
            body.append(_text(W, y + row_height * 0.68, r["note"], 10, "end"))
        y += row_height
    return _svg(W, H, body, label)


def _clip(text: str, width: int, size: float = 10.5) -> str:
    """Shorten a label that would not fit in `width` px (average glyph ~0.56 em)."""
    room = int(width / (size * 0.56)) - 1
    return text if len(text) <= room else text[: max(room - 1, 1)].rstrip() + "…"


def reliability(rows: Sequence[dict], lang: str, label: str, color: str, axis_x: str, axis_y: str) -> str:
    """Calibration diagram: observed frequency against mean predicted probability, per bin; dot area ~ days."""
    W, H = 360, 300
    L, R, T, B = 48, 14, 14, 40
    pw, ph = W - L - R, H - T - B

    def x(v):
        return L + v * pw

    def y(v):
        return T + (1 - v) * ph

    fmt = pct_axis(lang)
    body = []
    for v in (0, 0.25, 0.5, 0.75, 1):
        body.append(f'<line x1="{_n(L)}" x2="{_n(L + pw)}" y1="{_n(y(v))}" y2="{_n(y(v))}" stroke="{GRID}"/>')
        body.append(_text(L - 6, y(v) + 3.5, fmt(v), 9.5, "end"))
        body.append(_text(x(v), T + ph + 15, fmt(v), 9.5, "middle"))
    body.append(
        f'<line x1="{_n(x(0))}" y1="{_n(y(0))}" x2="{_n(x(1))}" y2="{_n(y(1))}" stroke="{MUTED}" stroke-dasharray="4 3"/>'
    )
    total = sum(r["count"] for r in rows) or 1
    pts = [r for r in rows if r["count"]]
    if pts:
        body.append(
            '<path d="'
            + " ".join(f"{'M' if i == 0 else 'L'}{_n(x(r['predicted']))},{_n(y(r['observed']))}" for i, r in enumerate(pts))
            + f'" fill="none" stroke="{color}" stroke-width="1.6"/>'
        )
    for r in pts:
        rad = 3 + 9 * (r["count"] / total) ** 0.5
        tip = f"{fmt(r['predicted'])} → {fmt(r['observed'])} ({r['count']})"
        body.append(
            f'<circle cx="{_n(x(r["predicted"]))}" cy="{_n(y(r["observed"]))}" r="{_n(rad)}" fill="{color}" fill-opacity="0.8" '
            f'stroke="#ffffff" stroke-width="1.5"><title>{_e(tip)}</title></circle>'
        )
    body.append(_text(L + pw / 2, H - 6, axis_x, 10, "middle", color=TEXT))
    body.append(
        f'<text x="12" y="{_n(T + ph / 2)}" font-size="10" fill="{TEXT}" text-anchor="middle" '
        f'transform="rotate(-90 12 {_n(T + ph / 2)})">{_e(axis_y)}</text>'
    )
    return _svg(W, H, body, label)


_TITLE = re.compile(r"<title>.*?</title>", re.S)


def for_pdf(svg: str, font: str = "Inter") -> bytes:
    """The SVG as fpdf2 draws it: tooltips removed (fpdf2 does not know <title>), the embedded font named."""
    svg = _TITLE.sub("", svg).replace(f'font-family="{FONT}"', f'font-family="{font}"')
    svg = svg.replace(' style="width:100%;height:auto"', "")
    return svg.encode("utf-8")


def size(svg: str) -> tuple[int, int]:
    """The (width, height) of an SVG made here."""
    m = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg)
    return (int(m.group(1)), int(m.group(2))) if m else (760, 220)
