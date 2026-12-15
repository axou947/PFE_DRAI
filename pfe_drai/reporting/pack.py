"""Risk-committee pack: one document a risk manager attaches to the committee file (docs/PACK.md).

It puts together what the app shows in separate tabs: today's regime and stress alarm, the items for
the committee, the historical stress tests of the chosen fund in % and in euros (with the contribution of each asset class), the
track record behind the signal, the other markets followed, method and limits, and an empty decisions table that the
committee fills in. It reuses the committee note's data (`build_note`) rather than forking it.

Where the numbers come from:
- the reading of the day, the scenarios and their impacts: the pipeline, as in the note;
- the track record and the other regions: the published, sealed entries of track_record/ (read, never recomputed).

HTML is self-contained (inline CSS and SVG) and holds no build time, so the same inputs give the same file and the same
SHA-256. The PDF uses fpdf2's core fonts (latin-1): symbols outside latin-1 are replaced by ASCII, icons are left out.
"""

from __future__ import annotations

import hashlib
import html
from pathlib import Path

import pandas as pd

from ..config import resolve
from ..i18n import fmt_date, fmt_eur, fmt_pct, t
from ..publish import board as _board
from ..publish import replay as _replay
from ..publish.page import EXPERIMENTAL, _live_track
from ..publish.record import find_backtest, read_live
from ..scenarios import Fund, impact_table, load_funds, load_library, rank_scenarios
from .note import _latin1, build_note

# Trade calls a generic market-risk document must never make (the disclaimer "not a buy or sell recommendation" may say
# "buy"/"sell"): checked by the tests in both languages.
FORBIDDEN = (
    "achetez",
    "vendez",
    "réduisez votre exposition",
    "nous recommandons",
    "you should buy",
    "you should sell",
    "reduce your exposure",
    "we recommend",
)


def _committee_points(regime: str, alarm_on: bool, lang: str) -> list[str]:
    """The same points as the public page's bulletin: process items for the committee, never trades."""
    points = [t("bul.do.alarm", lang)] if alarm_on and regime != "stress" else []
    n = 1
    while t(f"bul.do.{regime}.{n}", lang) != f"bul.do.{regime}.{n}":
        points.append(t(f"bul.do.{regime}.{n}", lang))
        n += 1
    return points


def build_pack(
    pipeline,
    lang: str = "fr",
    model: str | None = None,
    fund: Fund | None = None,
    date=None,
    top_k: int | None = None,
    aum: float | None = None,
    records_dir: Path | None = None,
    scenarios: list | None = None,
) -> dict:
    """Everything the pack shows, as plain data. `aum`: fund assets in euros (impacts then also in euros)."""
    settings = pipeline.settings
    note = build_note(pipeline, lang, model, fund=fund, date=date, top_k=top_k, scenarios=scenarios, aum=aum)
    state = pipeline.state(model, date)
    top_k = top_k or settings["scenarios"]["top_k"]
    assets, library = load_library(settings)
    scenarios = scenarios or library  # your own stocks' moves added, when given (scenarios/stocks.py)
    fund = fund or load_funds(settings)[1]
    ranking = rank_scenarios(scenarios, pd.Series(state.scores), pd.Series(state.probabilities)).head(top_k)
    impacts = impact_table(fund, scenarios, list(ranking["id"])).set_index("id")
    by_id = {s.id: s for s in scenarios}

    # Contribution of each asset class to each scenario's loss, in % of the fund (and in euros when assets are given).
    contrib = []
    for a in assets:
        if fund.weights.get(a, 0.0) <= 0:
            continue
        cells = [float(impacts.loc[i, a]) for i in ranking["id"]]
        contrib.append({"asset": t(f"asset.{a}", lang), "weight": fmt_pct(fund.weights[a], lang), "cells": cells})
    for k, w in fund.weights.items():  # single stocks of your own portfolio, after the asset classes
        if k.startswith("stock:") and w > 0:
            cells = [float(impacts.loc[i, k]) for i in ranking["id"]]
            label = t("portfolio.stock_label", lang, ticker=k.split(":", 1)[1])
            contrib.append({"asset": label, "weight": fmt_pct(w, lang), "cells": cells})
    totals = [float(impacts.loc[i, "total"]) for i in ranking["id"]]

    records = Path(records_dir) if records_dir else resolve(settings["publish"]["dir"])
    live = read_live(records)
    us = not settings.get("region")
    # The live scorecard scores the US publication only: another zone shows its own bulletins, never the US score.
    card = _board.read_scorecard(settings, records) if us else None
    track = _live_track({"unscored": True}, card) if us else None
    storms = _replay.live_episodes(card)
    found = find_backtest(records, settings)
    bt = found[1] if found else None
    board = _board.board(settings, records) if us else _board.board()
    regions = [r for r in board.get("regions", []) if r.get("date")]
    regime = state.regime
    return {
        "lang": lang,
        "note": note,
        "regime": regime,
        "weather": t(f"weather.{regime}", lang),
        "experimental": t(f"experimental.{regime}", lang) if regime in EXPERIMENTAL else "",
        "alarm_on": bool(state.alarm["on"]),
        "points": _committee_points(regime, bool(state.alarm["on"]), lang),
        "fund_name": fund.name.get(lang, fund.id),
        "aum": aum,
        "scenario_names": [by_id[i].name.get(lang, by_id[i].name["fr"]) for i in ranking["id"]],
        "totals": totals,
        "contrib": contrib,
        "live": {
            "days": len(live.entries),
            "first": live.first,
            "last": live.last["date"] if live.entries else None,
            "chain_ok": live.chain_ok,
            "anchored": sum(e["ots"] == "bitcoin" for e in live.entries),
            "track": track,
            "storms": storms,
            "series": [(e["date"], e.get("p_stress"), bool(e.get("alarm_on"))) for e in live.entries if e.get("regime")],
        },
        "backtest": None
        if bt is None
        else {
            "start": bt["period"]["start"],
            "end": bt["period"]["end"],
            "detected": bt["metrics"]["detected"],
            "episodes": bt["metrics"]["n_episodes"],
            "median_latency": bt["metrics"].get("median_latency"),
            "fp": bt["metrics"].get("false_positives_per_year"),
            "model_version": bt.get("model_version"),
        },
        "regions": [
            {
                "name": t(f"board.name.{r['region']}", lang),
                "date": r["date"],
                "weather": t(f"weather.{r['regime']}", lang),
                "regime": r["regime"],
                "alarm_on": bool(r.get("alarm_on")),
                "alarm_since": r.get("alarm_since"),
            }
            for r in regions
        ],
    }


# ---------------------------------------------------------------- shared text
def _lines(pack: dict) -> dict:
    """Every sentence of the pack once, for both renderers."""
    lang, note, live = pack["lang"], pack["note"], pack["live"]
    track, bt = live["track"], pack["backtest"]
    if live["days"]:
        trust = [t("pack.trust.days", lang, n=live["days"], first=fmt_date(live["first"], lang))]
        key = "pack.trust.chain_ok" if live["chain_ok"] else "pack.trust.chain_ko"
        trust.append(t(key, lang, n=live["anchored"], total=live["days"]))
    else:
        trust = [t("bul.empty", lang)]
    if track is not None:
        if track["detected"]:
            lat = track["median_latency"]
            n = abs(int(lat))
            days = f"{n} {t('bul.day' if n <= 1 else 'bul.days', lang)}"
            trust.append(
                t(
                    "pack.trust.live_ahead" if lat <= 0 else "pack.trust.live_late",
                    lang,
                    k=track["detected"],
                    n=track["episodes"],
                    days=days,
                )
            )
        else:
            trust.append(t("pack.trust.live_none", lang))
        trust.append(t("pack.trust.false", lang, n=track["false_alarms"]))
    if bt is not None:
        lat = bt["median_latency"]
        trust.append(
            t(
                "pack.trust.backtest",
                lang,
                k=bt["detected"],
                n=bt["episodes"],
                start=bt["start"][:4],
                end=bt["end"][:4],
                days="–" if lat is None else f"{abs(lat):.0f}",
                fp=f"{bt['fp']:.2f}".replace(".", "," if lang == "fr" else "."),
            )
        )
    trust.append(t("pack.trust.caveat", lang))
    colon = " : " if lang == "fr" else ": "
    regions = []
    for r in pack["regions"]:
        line = f"{r['name']} ({fmt_date(r['date'], lang)}){colon}{r['weather']}"
        if r["alarm_on"] and r["alarm_since"]:
            line += f" · {t('bul.storm_since', lang, date=fmt_date(r['alarm_since'], lang))}"
        regions.append(line)
    return {
        "title": t("pack.title", lang),
        "subtitle": f"{note['as_of']} · {note['fund']}",
        "trust": trust,
        "regions": regions,
    }


def _money(value: float, pack: dict) -> str:
    return fmt_eur(value * pack["aum"], pack["lang"]) if pack["aum"] else ""


# ---------------------------------------------------------------- HTML
CSS = """html{background:#eceae4}body{margin:0;padding:24px 12px;color:#0b0b0b;font:15px/1.55 Georgia,serif}
.sheet{max-width:860px;margin:0 auto 24px;background:#fff;padding:40px 52px;border-radius:4px;
box-shadow:0 2px 16px rgba(0,0,0,.08)}
.brand{font:700 12px system-ui,-apple-system,"Segoe UI",Arial,sans-serif;color:#2a78d6;letter-spacing:.1em;
text-transform:uppercase}
h1{font-size:28px;margin:6px 0 2px}h2{font-size:19px;margin:30px 0 8px;border-bottom:1px solid #e0dfdb;padding-bottom:4px}
.meta{color:#52514e;margin:0 0 14px}.warn{background:#fff4e0;border-left:4px solid #eda100;padding:8px 12px}
.today{display:grid;grid-template-columns:1.2fr 1fr;gap:16px}
.box{border:1px solid #e0dfdb;border-radius:8px;padding:14px 16px}.today .w{font:800 26px system-ui,Arial,sans-serif}
.today .r{color:#52514e;font-size:14px}.on{color:#c0362f;font-weight:700}.off{color:#0c7a50;font-weight:700}
.exp{display:inline-block;font:700 11px system-ui,Arial,sans-serif;text-transform:uppercase;background:#fff1cc;
padding:2px 8px;border-radius:99px;margin-left:8px;vertical-align:middle}
table{border-collapse:collapse;width:100%;margin:8px 0;font:13.5px system-ui,Arial,sans-serif}
th,td{border-bottom:1px solid #e0dfdb;padding:6px 8px;text-align:left}th{color:#52514e;font-weight:600}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}td.n{white-space:nowrap}
tr.total td{font-weight:700;border-top:2px solid #0b0b0b}
.small{font-size:12px;color:#52514e}.dec td{height:34px}
svg text{font:11px system-ui,Arial,sans-serif;fill:#6b6a66}
.foot{max-width:860px;margin:0 auto;color:#6b6a66;font:12px system-ui,Arial,sans-serif;text-align:center}
@media print{html{background:#fff}body{padding:0}.sheet{box-shadow:none;padding:0;max-width:none}}
@media (max-width:700px){.today{grid-template-columns:1fr}.sheet{padding:24px 18px}}"""


def _svg_live(series: list, lang: str) -> str:
    """Published P(stress) with the alarm days, as inline SVG (no script)."""
    pts = [(d, p, a) for d, p, a in series if p is not None]
    if len(pts) < 2:
        return ""
    W, H, L, R, T, B = 760, 190, 46, 12, 10, 24
    xs = [pd.Timestamp(d) for d, _, _ in pts]
    t0, t1 = xs[0], xs[-1]
    span = (t1 - t0).total_seconds() or 1

    def x(d):
        return L + (pd.Timestamp(d) - t0).total_seconds() / span * (W - L - R)

    def y(v):
        return T + (1 - v) * (H - T - B)

    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="P(stress)">']
    for (d, _, a), (nxt, _, _) in zip(pts, pts[1:] + [pts[-1]], strict=True):
        if a:  # an alarm day is shaded until the next published day (weekends included), the last one by a sliver
            w = max(x(nxt) - x(d), 3.0)
            out.append(f'<rect x="{x(d):.1f}" y="{T}" width="{w:.1f}" height="{H - T - B}" fill="#d6453d" opacity=".14"/>')
    for v in (0, 0.25, 0.5, 0.75, 1):
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#e6e5e0"/>')
        out.append(f'<text x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{int(v * 100)} %</text>')
    path = " ".join(f"{'M' if i == 0 else 'L'}{x(d):.1f},{y(p):.1f}" for i, (d, p, _) in enumerate(pts))
    out.append(f'<path d="{path}" fill="none" stroke="#4a3aa7" stroke-width="2.2"/>')
    for d, anchor in ((pts[0][0], "start"), (pts[len(pts) // 2][0], "middle"), (pts[-1][0], "end")):
        out.append(f'<text x="{x(d):.1f}" y="{H - 6}" text-anchor="{anchor}">{html.escape(fmt_date(d, lang))}</text>')
    out.append("</svg>")
    return "".join(out)


def to_pack_html(pack: dict) -> str:
    lang, note = pack["lang"], pack["note"]
    e = html.escape
    lines = _lines(pack)
    aum = bool(pack["aum"])

    def table(headers, rows, numeric=(), cls=""):
        head = "".join(f'<th class="n">{e(h)}</th>' if i in numeric else f"<th>{e(h)}</th>" for i, h in enumerate(headers))
        body = "".join(
            f"<tr{cls}>"
            + "".join(f'<td class="n">{e(c)}</td>' if i in numeric else f"<td>{e(c)}</td>" for i, c in enumerate(r))
            + "</tr>"
            for r in rows
        )
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    alarm_cls = "on" if pack["alarm_on"] else "off"
    exp = f'<span class="exp">{e(t("experimental", lang))}</span>' if pack["experimental"] else ""
    parts = [
        '<section class="sheet">',
        f'<div class="brand">Vigie · {e(t("pack.kicker", lang))}</div>',
        f"<h1>{e(lines['title'])}</h1><p class='meta'>{e(lines['subtitle'])}</p>",
    ]
    if note["synthetic"]:
        parts.append(f"<p class='warn'>{e(note['synthetic'])}</p>")
    parts += [
        f"<h2>{e(t('pack.s.today', lang))}</h2>",
        '<div class="today"><div class="box">',
        f'<div class="w">{e(pack["weather"])}{exp}</div><div class="r">{e(note["summary"])}</div>',
        f'<p class="{alarm_cls}">{e(note["alarm"])}</p><p>{e(note["regime_desc"])}</p>',
        f"<p class='small'>{e(pack['experimental'])}</p>" if pack["experimental"] else "",
        f'</div><div class="box"><b>{e(t("bul.committee", lang))}</b><ul>',
        "".join(f"<li>{e(p)}</li>" for p in pack["points"]),
        f'</ul><p class="small">{e(t("bul.not_advice", lang))}</p></div></div>',
        f"<h2>{e(t('pack.s.why', lang))}</h2><ul>" + "".join(f"<li>{e(w)}</li>" for w in note["why"]) + "</ul>",
        "<ul>" + "".join(f"<li>{e(c)}</li>" for c in note["changes"]) + "</ul>",
        f"<h2>{e(t('pack.s.crash', lang, fund=pack['fund_name']))}</h2>",
        f"<p class='small'>{e(t('pack.crash.help', lang))}</p>",
    ]
    scen_rows = [
        [s["name"], s["period"], s["regime"], s["relevance"], fmt_pct(v, lang, 1)] + ([_money(v, pack)] if aum else [])
        for s, v in zip(note["scenarios"], pack["totals"], strict=True)
    ]
    headers = [t(f"scen.col.{c}", lang) for c in ("scenario", "period", "regime", "relevance")]
    headers += [t("scen.col.impact", lang)] + ([t("scen.col.impact_eur", lang)] if aum else [])
    parts.append(table(headers, scen_rows, numeric=(3, 4, 5)))
    parts.append(f"<p class='small'>{e(t('pack.crash.by_asset', lang))}</p>")
    names = pack["scenario_names"]
    rows = [[c["asset"], c["weight"]] + [fmt_pct(v, lang, 2) for v in c["cells"]] for c in pack["contrib"]]
    rows.append([t("pack.total", lang), "100 %" if lang == "fr" else "100%"] + [fmt_pct(v, lang, 1) for v in pack["totals"]])
    body = table([t("scen.by_asset", lang), t("pack.weight", lang)] + names, rows, numeric=tuple(range(1, 2 + len(names))))
    body = body.replace("<tr><td>" + e(t("pack.total", lang)), '<tr class="total"><td>' + e(t("pack.total", lang)), 1)
    parts += [body, f"<p class='small'>{e(t('scen.indicative', lang))}</p>"]
    parts += [
        f"<h2>{e(t('pack.s.trust', lang))}</h2>",
        "<ul>" + "".join(f"<li>{e(x)}</li>" for x in lines["trust"]) + "</ul>",
        _svg_live(pack["live"]["series"], lang),
        f"<p class='small'>{e(t('pack.chart.help', lang))}</p>",
    ]
    if lines["regions"]:
        parts += [
            f"<h2>{e(t('pack.s.world', lang))}</h2>",
            "<ul>" + "".join(f"<li>{e(x)}</li>" for x in lines["regions"]) + "</ul>",
            f"<p class='small'>{e(t('board.note', lang))}</p>",
        ]
    parts += [
        f"<h2>{e(t('pack.s.decisions', lang))}</h2>",
        f"<p class='small'>{e(t('pack.decisions.help', lang))}</p>",
        '<table class="dec"><thead><tr>'
        + "".join(f"<th>{e(t(f'pack.dec.{k}', lang))}</th>" for k in ("decision", "owner", "due"))
        + "</tr></thead><tbody>"
        + "<tr><td></td><td></td><td></td></tr>" * 4
        + "</tbody></table>",
        f"<p>{e(t('pack.signature', lang))}</p>",
        f"<h2>{e(t('pack.s.method', lang))}</h2>",
        f"<p>{e(note['method'])}</p><p>{e(note['limits'])}</p>",
        f"<p class='small'>{e(note['disclaimer'])} {e(note['ai'])}</p><p class='small'>{e(note['sources'])}</p>",
        "</section>",
    ]
    content = "".join(parts)
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return (
        f"<!doctype html><html lang='{lang}'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{e(lines['title'])} · {e(note['as_of'])}</title><style>{CSS}</style></head><body>{content}"
        f"<p class='foot'>{e(t('pack.footer', lang, sha=digest[:16]))}</p></body></html>"
    )


# ---------------------------------------------------------------- PDF
def to_pack_pdf(pack: dict) -> bytes:
    """The same pack with fpdf2: headers, tables, a native P(stress) chart, page numbers and the pack fingerprint."""
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    lang, note = pack["lang"], pack["note"]
    lines = _lines(pack)
    footer_hash = hashlib.sha256(to_pack_html(pack).encode("utf-8")).hexdigest()[:16]
    as_of = note["as_of"]

    class Pack(FPDF):
        def header(self):
            self.set_font("Helvetica", "B", 8)
            self.set_text_color(42, 120, 214)
            self.cell(0, 5, _latin1(f"VIGIE · {t('pack.kicker', lang).upper()}"), new_x="LMARGIN", new_y="NEXT")
            self.set_text_color(0, 0, 0)
            self.ln(2)

        def footer(self):
            self.set_y(-12)
            self.set_font("Helvetica", "", 7.5)
            self.set_text_color(110, 110, 106)
            text = f"{as_of} · {t('pack.footer', lang, sha=footer_hash)} · {self.page_no()}/{{nb}}"
            self.cell(0, 5, _latin1(text), align="C")
            self.set_text_color(0, 0, 0)

    pdf = Pack()
    pdf.alias_nb_pages()
    pdf.set_creation_date(pd.Timestamp(2026, 1, 1, tz="UTC").to_pydatetime())  # fixed: same inputs, same bytes
    pdf.set_auto_page_break(True, margin=16)
    pdf.add_page()
    w = pdf.w - pdf.l_margin - pdf.r_margin

    def para(text, size=10, style="", gap=1.5, color=(0, 0, 0)):
        pdf.set_text_color(*color)
        pdf.set_font("Helvetica", style, size)
        pdf.multi_cell(w, size * 0.5, _latin1(text))
        pdf.ln(gap)
        pdf.set_text_color(0, 0, 0)

    def heading(text):
        if pdf.get_y() > pdf.h - 45:
            pdf.add_page()
        pdf.ln(3)
        para(text, 13, "B", 0.5)
        pdf.set_draw_color(224, 223, 219)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + w, pdf.get_y())
        pdf.ln(2.5)

    def bullets(items, size=10):
        for item in items:
            para(f"- {item}", size, gap=0.8)

    def room(mm):
        """Start a new page unless `mm` millimetres are left: a caption stays with its table."""
        if pdf.get_y() + mm > pdf.h - 18:
            pdf.add_page()

    def table(headers, rows, widths, numeric=(), bold_last=False, row_height=None):
        """fpdf2 table: cells wrap, numbers right-aligned; kept on one page when it fits on one."""
        needed = 8 + len(rows) * (row_height or 6.5)
        if pdf.get_y() + needed > pdf.h - 18 and needed < pdf.h - 40:
            pdf.add_page()
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_draw_color(224, 223, 219)
        pdf.set_fill_color(255, 255, 255)
        align = tuple("RIGHT" if i in numeric else "LEFT" for i in range(len(headers)))
        heading_style = FontFace(emphasis="BOLD", color=(82, 81, 78), fill_color=(247, 246, 243))
        with pdf.table(
            col_widths=widths,
            text_align=align,
            borders_layout="HORIZONTAL_LINES",
            headings_style=heading_style,
            line_height=4.2,
            padding=1.2,
            width=w,
            min_row_height=row_height,
        ) as tbl:
            tbl.row([_latin1(h) for h in headers])
            for r_i, r in enumerate(rows):
                style = FontFace(emphasis="BOLD") if bold_last and r_i == len(rows) - 1 else None
                tbl.row([_latin1(str(c)) for c in r], style=style)
        pdf.ln(2)

    para(lines["title"], 20, "B", 0.5)
    para(lines["subtitle"], 10, gap=2, color=(82, 81, 78))
    if note["synthetic"]:
        para(note["synthetic"], 10, "B", color=(140, 90, 0))
    heading(t("pack.s.today", lang))
    exp = f" ({t('experimental', lang)})" if pack["experimental"] else ""
    para(pack["weather"] + exp, 16, "B", 0.5)
    para(note["summary"], 10)
    para(note["alarm"], 10, "B", color=(192, 54, 47) if pack["alarm_on"] else (12, 122, 80))
    para(note["regime_desc"], 10)
    if pack["experimental"]:
        para(pack["experimental"], 8.5, "I", color=(82, 81, 78))
    para(t("bul.committee", lang), 11, "B", 0.8)
    bullets(pack["points"])
    para(t("bul.not_advice", lang), 8.5, "I", color=(82, 81, 78))
    heading(t("pack.s.why", lang))
    bullets(note["why"], 9.5)
    bullets(note["changes"], 9.5)

    heading(t("pack.s.crash", lang, fund=pack["fund_name"]))
    para(t("pack.crash.help", lang), 8.5, color=(82, 81, 78))
    aum = bool(pack["aum"])
    headers = [t(f"scen.col.{c}", lang) for c in ("scenario", "regime", "relevance", "impact")]
    headers += [t("scen.col.impact_eur", lang)] if aum else []
    widths = [38, 22, 13, 14] + ([13] if aum else [])
    rows = [
        [s["name"], s["regime"], s["relevance"], fmt_pct(v, lang, 1)] + ([_money(v, pack)] if aum else [])
        for s, v in zip(note["scenarios"], pack["totals"], strict=True)
    ]
    table(headers, rows, widths, numeric=(2, 3, 4))
    room(20 + 7 * (len(pack["contrib"]) + 2))
    para(t("pack.crash.by_asset", lang), 8.5, color=(82, 81, 78))
    names = pack["scenario_names"]
    rows = [[c["asset"], c["weight"]] + [fmt_pct(v, lang, 2) for v in c["cells"]] for c in pack["contrib"]]
    rows.append([t("pack.total", lang), "100 %" if lang == "fr" else "100%"] + [fmt_pct(v, lang, 1) for v in pack["totals"]])
    table(
        [t("scen.by_asset", lang), t("pack.weight", lang)] + names,
        rows,
        [26, 10] + [64 / len(names)] * len(names),
        numeric=tuple(range(1, 2 + len(names))),
        bold_last=True,
    )
    para(t("scen.indicative", lang), 8, "I", color=(82, 81, 78))

    heading(t("pack.s.trust", lang))
    bullets(lines["trust"], 9.5)
    series = [(d, p, a) for d, p, a in pack["live"]["series"] if p is not None]
    if len(series) >= 2:
        if pdf.get_y() > pdf.h - 70:
            pdf.add_page()
        x0, y0, cw, ch = pdf.l_margin + 10, pdf.get_y() + 2, w - 12, 42
        t0, t1 = pd.Timestamp(series[0][0]), pd.Timestamp(series[-1][0])
        span = (t1 - t0).total_seconds() or 1

        def px(d):
            return x0 + (pd.Timestamp(d) - t0).total_seconds() / span * cw

        def py(v):
            return y0 + (1 - v) * ch

        pdf.set_fill_color(246, 218, 216)
        for (d, _, a), (nxt, _, _) in zip(series, series[1:] + [series[-1]], strict=True):
            if a:
                pdf.rect(px(d), y0, max(px(nxt) - px(d), 0.8), ch, style="F")
        pdf.set_draw_color(225, 224, 219)
        pdf.set_font("Helvetica", "", 7)
        for v in (0, 0.5, 1):
            pdf.line(x0, py(v), x0 + cw, py(v))
            pdf.text(pdf.l_margin, py(v) + 1, f"{int(v * 100)}%")
        pdf.set_draw_color(74, 58, 167)
        pdf.set_line_width(0.6)
        for (d1, p1, _), (d2, p2, _) in zip(series, series[1:], strict=False):
            pdf.line(px(d1), py(p1), px(d2), py(p2))
        pdf.set_line_width(0.2)
        for d in (series[0][0], series[-1][0]):
            pdf.text(px(d) - 7, y0 + ch + 4, _latin1(fmt_date(d, lang)))
        pdf.set_y(y0 + ch + 7)
        para(t("pack.chart.help", lang), 8, color=(82, 81, 78))
    if lines["regions"]:
        heading(t("pack.s.world", lang))
        bullets(lines["regions"], 9.5)
        para(t("board.note", lang), 8, color=(82, 81, 78))

    room(95)
    heading(t("pack.s.decisions", lang))
    para(t("pack.decisions.help", lang), 8.5, color=(82, 81, 78))
    table([t(f"pack.dec.{k}", lang) for k in ("decision", "owner", "due")], [["", "", ""]] * 4, [60, 22, 18], row_height=11)
    para(t("pack.signature", lang), 10, gap=2)
    heading(t("pack.s.method", lang))
    para(note["method"], 9)
    para(note["limits"], 9)
    for key in ("disclaimer", "ai", "sources"):
        para(note[key], 8, color=(82, 81, 78))
    return bytes(pdf.output())
