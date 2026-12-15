# PFE DRAI — détection de régimes de marché + IA

Outil de détection de régimes de marché explicable, avec stress tests conditionnés au régime
et note de comité des risques. Interface et rapports en **français et en anglais**.

> ⚠ Tant qu'aucune API n'est branchée, l'application tourne sur des **données simulées**
> (`data.provider: synthetic`). Elles reproduisent les grandes crises depuis 2000 pour que tout
> soit testable, mais ne décrivent pas le marché réel. Voir [Brancher une API](#brancher-une-vraie-source-de-données).

## Démarrer en 2 minutes

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell : .venv\Scripts\Activate.ps1
pip install -e ".[app,dev]"

python -m pfe_drai app             # tableau de bord sur http://localhost:8501
```

Le premier lancement calcule le walk-forward des trois modèles (environ 30 secondes),
puis le résultat est mis en cache dans `data_cache/`.

## Ce que fait l'application

| Écran | Contenu |
|---|---|
| **Tableau de bord** | régime actuel et probabilités (probabilité de stress calibrée), alarme de stress (active ou non, depuis quand), les 3 dimensions (stress, croissance, inflation), « Pourquoi ce régime » (contribution de chaque indicateur à chaque score, ce qui ferait basculer la règle et de combien chaque indicateur devrait bouger seul, ce qui a fait bouger l'alarme de stress depuis une semaine : docs/EXPLAIN.md), « Ce que dit l'historique » (durée habituelle du régime, jours écoulés, régime suivant observé par le passé : fréquences, jamais une prévision, docs/OUTLOOK.md), ce qui a changé en une semaine, historique des régimes sur l'indice actions |
| **Apprendre (débutant)** et **Apprendre (pro)** | deux onglets pédagogiques, même contenu à deux niveaux : l'économie américaine du jour (indicateurs, voyants de récession), probabilités de baisse, statu quo ou hausse de la Fed selon trois méthodes (bons du Trésor, règles de Taylor, précédents historiques), 26 fiches concepts macro et micro (pourquoi c'est bon, mauvais, ce qui vient ensuite), carte des liens de cause à effet, leçons d'histoire, laboratoire (calculateurs), glossaire, quiz ; le tuteur IA GAMA est affiché mais « bientôt disponible » (docs/LEARN.md) |
| **Marchés mondiaux** | carte de 20 marchés actions (ETF pays cotés aux États-Unis à la place des indices sous licence) : performance de 1 jour à 1 an, ou état de stress de marché propre à chaque pays (calme, tendu, stress) ; zoom par zone, date libre et épisodes passés à revoir, détail d'un pays au clic, part des marchés en stress comparée au régime US, tableau exportable (docs/WORLD.md) |
| **Historique** | latence de détection par épisode, fausses alertes par an, fiabilité de la probabilité de stress (courbe de calibration, Brier, ECE, avant et après calibration), comparaison des modèles, track record publié |
| **Track record** | la page publique du track record : chaque jour publié (régime, probabilité de stress, alarme, empreinte SHA-256, horodatage Bitcoin), chaque épisode de stress et son délai de détection, chaque alarme, fausses alarmes comprises ; le backtest 2009-2026 à part, clairement séparé du réel (docs/TRACK_RECORD.md) |
| **Alertes** | changement de régime, alarme de stress, alerte précoce à 1 semaine, mouvements brusques ; filtres par type et période |
| **Scénarios et comité** | scénarios de stress historiques classés selon le régime actuel, impact sur un fonds type (pondérations modifiables) ou sur votre propre portefeuille (CSV collé ou déposé, lu en mémoire seulement, jamais enregistré : docs/PORTFOLIO.md), actions en direct par leur ticker (rendement total réalisé, ou rendement implicite par le bêta au S&P 500 si l'action n'était pas encore cotée, converti en euros), contribution par position, note de comité des risques en PDF / HTML / Markdown, et dossier de comité complet en PDF / HTML (docs/PACK.md) |

Dans la barre latérale : langue FR/EN, source de données, modèle, date d'analyse (pour revoir
n'importe quel jour passé) et seuil d'alarme (score du détecteur).

## Ligne de commande

```bash
python -m pfe_drai status                     # régime du jour
python -m pfe_drai --lang en backtest         # métriques hors échantillon des 3 modèles
python -m pfe_drai report --format pdf        # note de comité (md, html ou pdf)
python -m pfe_drai pack --aum 50              # dossier de comité complet, impacts aussi en euros (docs/PACK.md)
python -m pfe_drai --provider fred prepare    # avant une démo : télécharge, enregistre et ajuste les modèles ; l'app s'ouvre ensuite en quelques secondes (docs/FAST_START.md)
python -m pfe_drai --provider fred app --offline  # sans réseau : dernières données enregistrées
python -m pfe_drai --provider fred episodes   # épisodes de stress datés par la règle gelée
python -m pfe_drai --provider fred states     # comment les états du modèle sont nommés (docs/REGIMES.md)
python -m pfe_drai --provider fred explain --date 2020-03-16  # pourquoi ce régime, ce qui le ferait basculer (docs/EXPLAIN.md)
python -m pfe_drai --provider fred outlook                    # durée habituelle du régime et suite observée (fréquences, docs/OUTLOOK.md)
python -m pfe_drai --provider fred scenarios --portfolio mon_portefeuille.csv  # impact de chaque scénario historique sur vos poids (docs/PORTFOLIO.md)
python -m pfe_drai --provider fred holdout    # holdout pré-enregistré du détecteur v2 (docs/DETECTION_V2.md)
python -m pfe_drai --provider fred calibration  # la probabilité de stress est-elle fiable ? (docs/CALIBRATION.md)
python -m pfe_drai --provider fred slowdown --holdout  # Ralentissement : choix des indicateurs de croissance, 1999-2009 (docs/SLOWDOWN.md)
python -m pfe_drai --provider fred slowdown --v23  # Ralentissement affiché v2.3 : sélection puis décision, une seule exécution (docs/SLOWDOWN_V23.md)
python -m pfe_drai --provider fred slowdown     # Ralentissement : avant / après, contre l'indice d'activité de la Fed de Chicago
python -m pfe_drai --provider fred overheating  # Surchauffe : un vote par indicateur ou par source, contre l'inflation PCE de base (docs/INFLATION.md)
python -m pfe_drai --provider fred data       # historique couvert par chaque série, début du hors-échantillon
python -m pfe_drai --region uk data          # même chose pour une autre zone : euro, uk, japan, em (docs/REGIONS.md)
python -m pfe_drai --provider fred publish    # entrée du jour dans track_record/ (données réelles uniquement)
python -m pfe_drai health --offline          # le job quotidien est-il en bonne santé ? jour manquant, intégrité, horodatage (docs/OPERATIONS.md)
python -m pfe_drai --provider fred health     # + fraîcheur de chaque série de données (clés requises)
python -m pfe_drai board                      # vue mondiale : chaque zone publiée côte à côte, telle que publiée, + tableau des challengers (aucune clé)
python -m pfe_drai --provider fred track-record --out preview  # aperçu de la page publique du track record (docs/TRACK_RECORD.md)
python -m pfe_drai --provider fred world --date 2020-03-16   # marchés mondiaux : performance et état de stress (docs/WORLD.md)
python -m pfe_drai thesis --lang fr --format html --out thesis  # rapport méthode et résultats (docs/thesis/), chiffres lus dans les enregistrements
python -m pfe_drai thesis --check             # les résultats imprimés dans docs/ concordent-ils avec les enregistrements de backtest ?
python -m pfe_drai api                        # API REST sur http://localhost:8000/docs
```

API : `GET /regime`, `/regime/explain`, `/regime/outlook`, `/board`, `/challengers`, `/regime/history`, `/regime/states`, `/metrics`, `/calibration`, `/scenarios`, `POST /scenarios/portfolio` (votre CSV, non conservé), `/report` (paramètres `lang`, `model`, `date`…).

## Méthode

- **Régimes sur 3 dimensions** : stress, croissance, inflation. 12 indicateurs point-in-time
  (z-scores sur l'historique disponible à chaque date ; séries révisées — inscriptions au chômage,
  production industrielle, CPI — lues dans ALFRED en première publication, datées du jour de publication).
  Avant HYG (2007), le crédit investment grade (LQD/IEF, 2002) prend le relais : historique réel dès 2004.
- **4 régimes** : Expansion, Surchauffe inflationniste, Ralentissement, Stress / crise, définis par
  une règle transparente sur les trois scores (`regimes.rule` dans `config/settings.yaml`).
  Chaque état d'un modèle non supervisé prend le nom du régime dont le centre (jour moyen de ce
  régime selon la règle, sur la période d'apprentissage) est le plus proche : rien n'est fixé à la
  main, et un régime absent de l'historique ne nomme aucun état. `python -m pfe_drai states`
  montre ce nommage à chaque réapprentissage. Voir [docs/REGIMES.md](docs/REGIMES.md).
- **Un vrai régime de Ralentissement (v2.2, adopté le 2026-10-01)** : le score de croissance ne compte
  plus la pente de la courbe des taux (un indicateur avancé, pas la croissance du moment), est
  mis à l'échelle de façon robuste (médiane et écart interquartile : 2020 n'écrase plus les années
  suivantes) et lissé sur un mois ; le seuil devient 0 (croissance sous sa médiane historique).
  Contrôlé contre une référence extérieure, l'indice d'activité de la Fed de Chicago (CFNAI) : un état
  Ralentissement existe dans 83 % des réapprentissages (0 % avant), détection et calibration inchangées. Voir [docs/SLOWDOWN.md](docs/SLOWDOWN.md).
- **5 modèles** : k-means (référence), Statistical Jump Model (régimes persistants, filtrage causal),
  gradient boosting qui prévoit le régime à 1 semaine, `onset` (détecteur de début de stress appris
  sur les épisodes gelés à partir d'indicateurs de marché quotidiens) et `combined` (par défaut) :
  les régimes du jump model avec P(stress) = max(jump, gbm, onset). v2 adoptée le 2026-10-01 après un
  protocole pré-enregistré : 11/11 épisodes réels détectés, latence médiane −3 jours, 1,26 fausse
  alerte par an. Voir [docs/DETECTION_V2.md](docs/DETECTION_V2.md) (v1 : [docs/DETECTION.md](docs/DETECTION.md)).
- **Probabilité de stress calibrée** : le maximum des trois modèles est un bon score de détection
  mais pas une probabilité. Une régression logistique à deux paramètres (Platt scaling), réestimée
  sur les seuls jours passés, le transforme en fréquence à laquelle le stress a réellement suivi.
  L'alarme de stress lit toujours le score du détecteur : la détection ne change pas.
  Adoptée le 2026-10-01 après un test pré-enregistré sur données réelles (2009-2026) : Brier
  0,100 → 0,091, erreur de calibration (ECE) 0,083 → 0,042. Voir [docs/CALIBRATION.md](docs/CALIBRATION.md).
- **Validation** : walk-forward à fenêtre croissante ; épisodes de stress datés par une règle
  gelée le 2026-10-01 (son hash est dans `validation.episodes.frozen` ; le code refuse une règle
  modifiée) ; latence publiée pour chaque épisode ; fausses alertes par an ; Brier, log loss et
  erreur de calibration (ECE) de la probabilité de stress, contre l'événement « dans un épisode ou
  un épisode commence dans les 5 jours ».
- **Track record** : un JSON par jour ouvré, publié par GitHub Actions (`publish.yml`, 22h30 UTC),
  sur données réelles uniquement. Hash SHA-256 chaîné dans `track_record/index.csv`, hash de la
  règle d'épisodes dans chaque entrée, preuve OpenTimestamps (ancrée dans Bitcoin).
  Secrets GitHub requis : `FRED_API_KEY` et `TIINGO_API_KEY`. La même tâche construit la page publique
  (`track_record/index.html`, `fr.html`) : chaque alarme et chaque délai, en réel puis en backtest,
  publiable sur GitHub Pages. Voir [docs/TRACK_RECORD.md](docs/TRACK_RECORD.md).

- **Rapport méthode et résultats** : `python -m pfe_drai thesis` assemble un document FR/EN (Markdown, HTML, PDF) à partir de
  `docs/thesis/`. Les chiffres ne sont pas recopiés : ce sont des repères `{{...}}` lus dans les enregistrements de backtest, les
  réglages et le suivi réel ; les résultats qui n'existent que dans les pré-enregistrements sont cités textuellement, avec leur commit ;
  `--check` fait échouer la commande si un document imprime un chiffre que l'enregistrement de la même version ne reproduit pas.
  Voir [docs/thesis/README.md](docs/thesis/README.md).

- **Autres zones (expérimentales)** : `--region euro`, `uk`, `japan` ou `em` applique le même modèle aux données de la zone
  (BCE/Eurostat ; Banque d'Angleterre, ministère des Finances japonais, OCDE, BRI : aucune nouvelle clé). Chaque zone a sa règle
  de décision pré-enregistrée et n'est publiée que si elle la passe ; la zone euro ne l'a pas passée ; le Royaume-Uni, le Japon et les émergents l'ont passée (2026-10-03) et sont publiés
  chaque jour dans `track_record/<zone>/`.
  Voir [docs/EURO.md](docs/EURO.md) et [docs/REGIONS.md](docs/REGIONS.md).

Détails : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Brancher une vraie source de données

Tout passe par `config/settings.yaml`, sans toucher au code :

| Source | Réglage | Remarque |
|---|---|---|
| Données simulées | `provider: synthetic` | par défaut |
| Fichiers CSV | `provider: csv` | un fichier `date,value` par série dans `data_cache/csv/` |
| FRED + Tiingo (données réelles) | `provider: fred` + variables `FRED_API_KEY` et `TIINGO_API_KEY` | clés gratuites ; macro et VIX depuis FRED, ETF (SPY, HYG, LQD, IEF) depuis Tiingo via `fred_fallback: tiingo` |
| FRED seul | `provider: fred`, `fred_fallback: synthetic` | les ETF restent simulés |
| Yahoo Finance | `provider: yahoo` + `pip install -e ".[yahoo]"` | usage recherche uniquement |

Pour une nouvelle API : une classe dans `pfe_drai/data/`, héritée de `DataProvider`, décorée
par `@register`, qui renvoie les séries de `pfe_drai/data/catalog.py`. Voir la marche à suivre
dans [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#ajouter-une-source-de-données).

## Structure

```
config/        settings.yaml (tous les réglages), scenarios.yaml, funds.yaml, markets.yaml (carte du monde),
               learn/ (indicateurs, calendrier FOMC, fiches, glossaire, épisodes des pages Apprendre)
pfe_drai/
  data/        sources : synthetic, csv, fred, yahoo ; catalogue des séries
  features/    12 indicateurs point-in-time -> scores stress / croissance / inflation
  regimes.py   définitions, couleurs, règle d'étiquetage, nommage des états
  models/      kmeans, jump, gbm, onset, combined, calibrateur de P(stress) (interface commune + registre)
  validation/  walk-forward, datation des épisodes, latence, fausses alertes, calibration
  scenarios/   bibliothèque de stress, sélection selon le régime, impact sur un fonds ou votre portefeuille
  reporting/   note et dossier de comité FR/EN (Markdown, HTML, PDF)
  thesis/      rapport méthode et résultats FR/EN assemblé depuis docs/thesis/ et les enregistrements
  publish/     publication quotidienne horodatée, page publique du track record
  alerts.py    règles d'alerte
  health.py    santé du job quotidien : jour manquant, intégrité, fraîcheur des sources (docs/OPERATIONS.md)
  nyse.py      calendrier de la Bourse de New York (jours fériés, jour attendu)
  learn/       pages Apprendre : données FRED, probabilités Fed, fiches, glossaire, histoire (docs/LEARN.md)
  world.py     marchés mondiaux : prix des ETF pays, état de stress par pays, diffusion
  pipeline.py  enchaîne tout ; utilisé par l'app, l'API, la CLI et les tests
  i18n/        t(clé, langue) ; textes dans locales/fr.json et locales/en.json
app/           tableau de bord Streamlit
api/           API FastAPI
docs/thesis/   chapitres du rapport (un fichier par chapitre et langue), manifest.yaml, références à compléter
track_record/  publications quotidiennes, backtest gelé (backtest/) et page publique (index.html, fr.html)
tests/         pytest
```

## Tests

```bash
pytest -q && ruff check .
```

---

Information générale sur les marchés, identique pour tous. Ne constitue pas un conseil en investissement.
