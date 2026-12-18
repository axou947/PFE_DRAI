"""Film the Vigie demo video (90 s) from the real app, hands-free.

What it does
    Opens the Vigie app already running on your PC (real data), plays the demo path at the pace of the
    voice-over (context card, dashboard, stress tests for a 120 M EUR fund, committee note, November
    storm replay, closing card), and saves:
        vigie-demo.webm         the screen video (1920x1080), no sound
        vigie-demo-voix.srt     the voice-over lines at the exact second they must be read (subtitles too)
        vigie-demo-timing.txt   start of each shot, to cut or re-record one shot
        note-comite-*.pdf       the committee note downloaded during the demo

Before running (Windows PowerShell, once)
    pip install playwright
    python -m playwright install chromium

Run (two PowerShell windows)
    1)  cd C:\\Users\\gABRIEL\\PFE_DRAI ; git pull ; python -m pfe_drai --provider fred prepare ; python -m pfe_drai --provider fred app
    2)  python record_demo.py --url http://localhost:8501
        (use the port the app prints: 8501, or 8502 if another app already uses 8501)

Options: --aum 120 for the fund size in M EUR, --speed 1.1 to stretch every
shot by 10 % if your reading is slower, --no-cards to film only the app.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

# Video size. Smaller than full HD on purpose: the app's text then fills more of the frame and reads on a projector.
W, H = 1600, 900

# Voice-over, one line per shot, about 2.4 words a second (calm French reading). Shot lengths add up to 90 s.
SHOTS = {
    "fr": [
        ("contexte", 15, "20 novembre 2026 : le S&P 500 perd 3,7 % en une séance. Le comité des risques veut savoir "
                         "quelle crise tester, et combien le fonds perdrait. Aujourd'hui, cette note prend une "
                         "demi-journée, à la main."),
        ("tableau", 20, "Voici Vigie. Chaque soir après la clôture, il lit douze indicateurs publics : crédit, "
                        "volatilité, taux, croissance, inflation. Il en déduit le régime de marché, avec une "
                        "probabilité calibrée, l'alarme de stress, et ce qui explique cette lecture."),
        ("scenarios", 22, "Pour un fonds de 120 millions d'euros, Vigie compare la situation du jour aux neuf crises "
                          "de sa bibliothèque, retient les trois plus proches, et calcule la perte du fonds, "
                          "en pourcentage et en euros. La sélection est recalculée chaque soir : si le marché change, "
                          "les crises testées changent aussi."),
        ("note", 18, "La note de comité est pré-remplie : synthèse, régime, stress tests, fiabilité du signal, "
                     "décisions à signer. Le responsable des risques la relit, la télécharge, et l'archive."),
        ("resultat", 15, "Résultat en conditions réelles : le 19 novembre, Vigie a donné l'alarme un jour avant "
                         "la baisse, sans aucune fausse alerte depuis octobre. Et la note de comité se prépare en "
                         "cinq minutes, au lieu d'une demi-journée."),
    ],
}

LABELS = {
    "fr": dict(scen="Scénarios et comité", replay="Épisode de stress", dash="Tableau de bord",
               aum="Encours du fonds (M€)", why="Pourquoi ce régime", crises="Crises historiques les plus proches",
               impact="Impact des scénarios retenus", note="Note de comité des risques", pdf="Télécharger la note (PDF)",
               slider="Séance"),
}

CARDS = {
    "fr": [
        ("20 novembre 2026", "S&P 500 : −3,7 % en une séance"),
        ("Comité des risques", "½ à 1 journée de préparation, à la main"),
    ],
    "end": {
        "fr": ("Vigie", "Alarme la veille de la baisse · aucune fausse alerte depuis octobre · note de comité en 5 min"),
    },
}

# A visible cursor: screen recordings hide the real one.
CURSOR_JS = """
(() => {
  const add = () => {
    if (document.getElementById('vg-cursor') || !document.body) return;
    const c = document.createElement('div');
    c.id = 'vg-cursor';
    c.style.cssText = 'position:fixed;left:-50px;top:-50px;width:26px;height:26px;margin:-13px 0 0 -13px;border-radius:50%;'
      + 'background:rgba(232,99,26,.35);border:2px solid #e8631a;z-index:2147483647;pointer-events:none;transition:transform .12s';
    document.body.appendChild(c);
    document.addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
    document.addEventListener('mousedown', () => c.style.transform = 'scale(.7)', true);
    document.addEventListener('mouseup', () => c.style.transform = 'scale(1)', true);
  };
  document.addEventListener('DOMContentLoaded', add);
  setInterval(add, 500);
  // Full-screen card drawn over the app: covers the first load, then shows the context and closing lines.
  const css = 'position:fixed;inset:0;z-index:2147483646;background:#0b1f3a;color:#fff;font-family:Arial,Helvetica,sans-serif;'
    + 'display:flex;flex-direction:column;justify-content:center;padding:0 160px;transition:opacity .5s';
  const cover = () => {
    let c = document.getElementById('vg-card');
    if (!c && document.body) { c = document.createElement('div'); c.id = 'vg-card'; c.style.cssText = css; document.body.appendChild(c); }
    return c;
  };
  if (!sessionStorage.getItem('vg-covered')) {
    sessionStorage.setItem('vg-covered', '1');
    const iv = setInterval(() => { if (cover()) clearInterval(iv); }, 20);
  }
  const st = document.createElement('style');
  st.textContent = '@keyframes vgin{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}'
    + '#vg-card .t{font-size:36px;color:#e8631a;opacity:0;animation:vgin .6s .1s forwards}'
    + '#vg-card .l{font-size:68px;font-weight:700;margin-top:18px;line-height:1.1;opacity:0;animation:vgin .7s .5s forwards}'
    + '#vg-card .s{font-size:34px;color:#b9c4d4;margin-top:28px;opacity:0;animation:vgin .7s 1s forwards}';
  document.addEventListener('DOMContentLoaded', () => document.head.appendChild(st));
  const cur = (v) => { const k = document.getElementById('vg-cursor'); if (k) k.style.visibility = v; };
  window.vgCard = (t, l) => { const c = cover(); c.style.opacity = 1; c.style.display = 'flex'; cur('hidden');
    c.innerHTML = `<div class="t">${t}</div><div class="l">${l}</div>`; };
  window.vgHide = () => { const c = document.getElementById('vg-card'); if (c) { c.style.opacity = 0; setTimeout(() => c.style.display = 'none', 500); } cur('visible'); };
})();
"""


class Demo:
    def __init__(self, page: Page, url: str, lang: str, aum: float, speed: float, out: Path):
        self.p, self.url, self.lang, self.aum, self.speed, self.out = page, url, lang, aum, speed, out
        self.L = LABELS[lang]
        self.t0 = time.monotonic()
        self.marks: list[tuple[str, float]] = []
        self.lead = 0.0

    # ---------------------------------------------------------------- helpers
    def now(self) -> float:
        return time.monotonic() - self.t0

    def running(self) -> bool:
        return self.p.evaluate(
            "() => { const w = document.querySelector('[data-testid=\"stStatusWidget\"]');"
            " return !!w && w.innerText.trim().length > 0; }"
        )

    def idle(self, settle: float = 0.6, timeout: float = 120, wait_start: float = 0.0) -> None:
        """Wait until Streamlit has finished its rerun (the 'Running...' widget is gone).

        wait_start: first wait up to this many seconds for the rerun to begin (a slow server on real data
        may not show 'Running...' at once, and the old figures would still be on screen)."""
        t = time.monotonic()
        while wait_start and time.monotonic() - t < wait_start and not self.running():
            time.sleep(0.1)
        end = time.monotonic() + timeout
        time.sleep(0.4)
        while time.monotonic() < end:
            running = self.p.evaluate(
                "() => !!document.querySelector('[data-testid=\"stStatusWidget\"]')"
                " && document.querySelector('[data-testid=\"stStatusWidget\"]').innerText.trim().length > 0"
            )
            if not running:
                break
            time.sleep(0.25)
        time.sleep(settle)

    def glide_to(self, locator, click: bool = False) -> None:
        locator.scroll_into_view_if_needed()
        box = locator.bounding_box()
        if not box:
            return
        self.p.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=25)
        time.sleep(0.25)
        if click:
            self.p.mouse.down()
            self.p.mouse.up()

    def scroll_main(self, top: float | None = None, to_text: str | None = None, offset: int = 120) -> None:
        """Smooth scroll of the app's main pane, to a pixel position or to the first element showing a text."""
        self.p.evaluate(
            """([top, text, offset]) => {
                const m = document.querySelector('[data-testid="stMain"]') || document.scrollingElement;
                let y = top;
                if (text !== null) {
                    const el = [...m.querySelectorAll('h1,h2,h3,h4,p,span,div')]
                        .find(e => e.childElementCount === 0 && e.textContent.trim().startsWith(text) && e.offsetParent);
                    if (!el) return;
                    y = el.getBoundingClientRect().top + m.scrollTop - offset;
                }
                m.scrollTo({top: y, behavior: 'smooth'});
            }""",
            [top, to_text, offset],
        )
        time.sleep(1.4)

    def hold_until(self, shot_end: float) -> None:
        left = shot_end - self.now()
        if left > 0:
            time.sleep(left)

    def tab(self, name: str) -> None:
        self.scroll_main(top=0)
        self.glide_to(self.p.get_by_role("tab", name=name), click=True)
        self.idle()

    def show_card(self, title: str, line: str) -> None:
        self.p.evaluate("([t, l]) => window.vgCard(t, l)", [title, line])

    def hide_card(self) -> None:
        self.p.evaluate("() => window.vgHide()")
        time.sleep(0.6)

    def collapse_sidebar(self) -> None:
        # Full width for the product: the sidebar (language, settings) is not part of the story.
        self.p.add_style_tag(content='[data-testid="stSidebar"],[data-testid="stSidebarCollapsedControl"],'
                                     '[data-testid="stExpandSidebarButton"]{display:none!important}')
        time.sleep(0.8)

    # ---------------------------------------------------------------- shots
    def run(self, cards: bool) -> None:
        shots = SHOTS[self.lang]
        # The video starts behind a navy cover while the app loads (the server was warmed up before).
        self.p.goto(self.url)
        self.p.wait_for_selector('[data-testid="stTabs"]', timeout=600_000)
        self.idle(settle=1.0, timeout=600)
        self.collapse_sidebar()
        self.lead = self.p.evaluate("() => performance.now() / 1000")  # navy seconds at the start of the video

        self.t0 = time.monotonic()
        end = 0.0
        for key, secs, _ in shots:
            start, end = end, end + secs * self.speed
            self.marks.append((key, start))
            getattr(self, f"shot_{key}")(start, end, cards)
            self.hold_until(end)


    def shot_contexte(self, start: float, end: float, cards: bool) -> None:
        if cards:
            (t1, l1), (t2, l2) = CARDS[self.lang]
            self.show_card(t1, l1)
            time.sleep((end - start) * 0.5)
            self.show_card(t2, l2)
            self.hold_until(end - 0.6)
        self.hide_card()

    def shot_tableau(self, start: float, end: float, cards: bool) -> None:
        self.tab(self.L["dash"])
        time.sleep(4.0)  # regime card, probability, alarm
        bars = self.p.locator('[data-testid="stPlotlyChart"]').first
        if bars.count():
            self.glide_to(bars)
        time.sleep(3.0)
        self.scroll_main(to_text=self.L["why"])
        self.hold_until(end - 0.5)

    def shot_scenarios(self, start: float, end: float, cards: bool) -> None:
        self.tab(self.L["scen"])
        time.sleep(1.5)
        aum = self.p.locator(f'input[aria-label="{self.L["aum"]}"]').first
        self.glide_to(aum, click=True)
        aum.fill("")
        aum.type(f"{self.aum:g}", delay=140)
        aum.press("Enter")
        self.idle(wait_start=4.0, settle=1.0)
        time.sleep(1.0)  # key figures in euros
        self.scroll_main(to_text=self.L["crises"])
        time.sleep(5.0)  # today's scores, the 3 crises kept
        charts = self.p.locator('[data-testid="stPlotlyChart"]')
        # The impact bar chart (in % and euros) is the last chart before the note.
        self.scroll_main(to_text=self.L["impact"], offset=60)
        if charts.count():
            time.sleep(0.5)
        self.hold_until(end - 0.5)

    def shot_note(self, start: float, end: float, cards: bool) -> None:
        self.scroll_main(to_text=self.L["note"], offset=40)
        time.sleep(0.8)
        # The PDF is drawn by the server when its button is clicked, which can take several seconds on real
        # data: click first, then leaf through the preview while it is being made.
        downloads = []
        self.p.on("download", downloads.append)
        btn = self.p.get_by_role("button", name=self.L["pdf"])
        self.glide_to(btn, click=True)
        time.sleep(1.0)
        # Leaf through the pages of the note, inside its preview frame.
        note, tallest = None, 0
        for f in self.p.frames[1:]:  # the note is the tallest embedded page
            try:
                hgt = f.evaluate("() => document.scrollingElement ? document.scrollingElement.scrollHeight : 0")
            except Exception:
                continue
            if hgt > tallest:
                note, tallest = f, hgt
        box = note.frame_element().bounding_box() if note else None
        if box:
            self.p.mouse.move(box["x"] + box["width"] / 2, box["y"] + 260, steps=20)
        for _ in range(12):
            if note is None or self.now() > end - 2.0:
                break
            note.evaluate("() => window.scrollBy({top: 280, behavior: 'smooth'})")
            time.sleep(0.8)
        limit = time.monotonic() + 60
        while not downloads and time.monotonic() < limit:
            time.sleep(0.2)
        self.idle(settle=0.3)
        try:
            d = downloads[0]
            d.save_as(self.out / d.suggested_filename)
        except Exception as exc:  # the video stays usable even if the PDF fails
            print(f"  (PDF not saved: {exc})")

    def shot_resultat(self, start: float, end: float, cards: bool) -> None:
        self.tab(self.L["replay"])
        time.sleep(1.5)  # alarm 19/11, episode 20/11, 1 day before
        slider = self.p.get_by_role("slider").first
        if slider.count():
            self.glide_to(slider, click=False)
            slider.focus()
            # 18/11 (calm) -> 19/11 (alarm on) -> 20/11 (first session of the storm)
            for k in ["ArrowLeft", "ArrowRight", "ArrowRight"]:
                if self.now() > end - 6.0:
                    break
                slider.press(k)
                self.idle(settle=0.8)
        if cards:  # the last 4 seconds: the closing card
            self.hold_until(end - 4.0)
            self.marks.append(("fin", self.now()))
            self.show_card(*CARDS["end"][self.lang])
        self.hold_until(end)

    # ---------------------------------------------------------------- outputs
    def write_srt(self, path: Path, shift: float = 0.0) -> None:
        def ts(x: float) -> str:
            ms = int(round(x * 1000))
            return f"{ms // 3_600_000:02d}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

        lines, n = [], 1
        starts = dict(self.marks)
        for key, secs, text in SHOTS[self.lang]:
            a = starts[key] + shift
            b = a + secs * self.speed
            # Two subtitles per shot so each stays readable.
            words = text.split()
            half = len(words) // 2
            for i, chunk in enumerate((" ".join(words[:half]), " ".join(words[half:]))):
                ca = a + 0.3 + i * (b - a) / 2
                cb = a + (i + 1) * (b - a) / 2 - 0.2
                lines.append(f"{n}\n{ts(ca)} --> {ts(cb)}\n{chunk}\n")
                n += 1
        path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://localhost:8501")
    ap.add_argument("--lang", default="fr", choices=["fr"])
    ap.add_argument("--aum", type=float, default=120.0, help="fund assets in M EUR (default 120)")
    ap.add_argument("--speed", type=float, default=1.0, help="stretch every shot (1.1 = 10 %% longer)")
    ap.add_argument("--out", default="video-demo", help="output folder (default ./video-demo)")
    ap.add_argument("--no-cards", action="store_true", help="no context and closing cards, only the app")
    ap.add_argument("--headless", action="store_true", help="no visible window (the video is recorded either way)")
    ap.add_argument("--browser-path", help="a Chromium executable, if not the one from 'playwright install'")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=args.headless, executable_path=args.browser_path, args=[f"--window-size={W},{H + 120}"])
        print("Warming up the app (first load can take a minute)...")
        warm = browser.new_page(viewport={"width": W, "height": H})
        warm.goto(args.url)
        warm.wait_for_selector('[data-testid="stTabs"]', timeout=600_000)
        time.sleep(3)
        warm.close()
        ctx = browser.new_context(
            viewport={"width": W, "height": H},
            record_video_dir=str(out / "_raw"),
            record_video_size={"width": W, "height": H},
            accept_downloads=True,
            locale="fr-FR",
        )
        ctx.add_init_script(CURSOR_JS)
        page = ctx.new_page()
        demo = Demo(page, args.url, args.lang, args.aum, args.speed, out)
        print("Recording...")
        demo.run(cards=not args.no_cards)
        video = page.video
        final = out / "vigie-demo-brut.webm"
        ctx.close()
        video.save_as(final)
        video.delete()
        browser.close()
    demo.write_srt(out / "vigie-demo-voix.srt", shift=demo.lead)
    with open(out / "vigie-demo-timing.txt", "w", encoding="utf-8") as f:
        f.write(f"The video opens on {demo.lead:.1f} s of navy screen (app loading): cut it, or start the voice there.\n")
        f.write("Shot start times in the video:\n")
        for key, start in demo.marks:
            f.write(f"{start + demo.lead:6.1f} s  {key}\n")
    print(f"Done: {final}\n      {out / 'vigie-demo-voix.srt'}\n      {out / 'vigie-demo-timing.txt'}")


if __name__ == "__main__":
    main()
