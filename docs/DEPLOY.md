# Putting the app online (Streamlit Community Cloud)

Free hosting made for Streamlit apps: it builds from this repository and redeploys on every push to
`main`. Limits (Streamlit docs, subject to change): 690 MB to 2.7 GB of memory; the app sleeps after
12 hours without a visit and any viewer wakes it with one click; one private app per workspace.

## Who can do it

Streamlit asks for **admin** rights on the repository. This repository belongs to a personal account
(`axou947`), so only its owner can deploy it from here. A fork works too, but the fork then has to be
kept in sync to show each evening's published entries (`track_record/`).

## Steps (about 5 minutes)

1. Sign in at <https://share.streamlit.io> with the GitHub account that owns the repository and allow
   Streamlit to read it.
2. **Create app > Deploy a public app from GitHub**: repository `axou947/PFE_DRAI`, branch `main`,
   main file path `app/streamlit_app.py`, app URL of your choice (for example `vigie`).
3. **Advanced settings**: Python **3.11**, then paste in **Secrets** the content of
   `.streamlit/secrets.toml.example` with the real keys (never commit them). Root-level secrets become
   environment variables, which is where the app already reads `FRED_API_KEY`, `TIINGO_API_KEY` and
   `PFE_DRAI_PROVIDER`.
4. **Deploy**. Dependencies come from `requirements.txt` (the package with its `app` extras). The first
   start downloads the data and fits the models, so it takes a few minutes; later visits use the cache.

## Private or public

- **Private (recommended for the jury and the partner SGPs)**: *Share > Only specific people can view
  this app*, then invite each person by email. They sign in with Google or with a one-time emailed link.
  Everything is shown, including the World markets tab.
- **Public (anyone with the link)**: add `PFE_DRAI_PUBLIC = "1"` to the secrets. The app then hides the
  World markets tab, whose ETF prices and returns are raw market data the Tiingo licence does not allow
  to display publicly (derived scores are allowed, docs/TRACK_RECORD.md), and the expert mode.

## After that

Nothing to maintain: each merge into `main`, including the nightly "Track record" commits, redeploys
the app. To change a key, edit the secrets in *App settings > Secrets*; the app restarts by itself.

Le démarrage rapide (copie du jour des données, mode `--offline`, commande `prepare`) marche aussi ici : la copie est gardée sur le disque de l'app tant qu'elle n'est pas redémarrée. Voir docs/FAST_START.md.
