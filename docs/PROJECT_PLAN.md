# Golf Betting Analytics Platform - Project Plan

> **Created:** January 2026  
> **Goal:** Build a historical golf betting dataset, create weighted + ML predictive models, and deploy an interactive backtest interface to Cloudflare.

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Technology Decisions](#technology-decisions)
3. [Data Sources](#data-sources)
4. [Milestone 1: Data Foundation](#milestone-1-data-foundation)
5. [Milestone 2: Feature Engineering + Models](#milestone-2-feature-engineering--models)
6. [Milestone 3: Cloudflare Deployment](#milestone-3-cloudflare-deployment)
7. [File Structure](#file-structure)
8. [Resume Points](#resume-points)
9. [Appendix: API Endpoints](#appendix-api-endpoints)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        LOCAL PYTHON (Run Once)                              │
│                                                                             │
│   DataGolf API ──▶ ETL Pipeline ──▶ SQLite DB ──▶ Feature Engineering      │
│                                                        │                    │
│                                          ┌─────────────┴─────────────┐      │
│                                          ▼                           ▼      │
│                                   Weighted Scoring          Logistic Reg    │
│                                          │                           │      │
│                                          └─────────────┬─────────────┘      │
│                                                        ▼                    │
│                                                  Export to SQL              │
└────────────────────────────────────────────────────────┬────────────────────┘
                                                         │
                                                         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                        CLOUDFLARE (Always On)                               │
│                                                                             │
│   ┌──────────┐      ┌──────────────┐      ┌─────────────────────┐          │
│   │    D1    │◀────▶│   Workers    │◀────▶│   Astro on Pages    │◀── User  │
│   │ Database │      │     API      │      │       (UI)          │          │
│   └──────────┘      └──────────────┘      └─────────────────────┘          │
└─────────────────────────────────────────────────────────────────────────────┘
```

**How it works:**

1. **Local Python (Milestones 1-2):** Fetch data from DataGolf API, build database, engineer features, train ML model
2. **Export to D1:** Push precomputed features + ML coefficients to Cloudflare D1
3. **Cloudflare Workers:** API that runs backtest with either weighted scoring or ML mode
4. **Cloudflare Pages:** Astro-based UI deployed to personal site

---

## Technology Decisions

| Component | Choice | Rationale |
|-----------|--------|-----------|
| **Local ETL** | Python + pandas | Best for data wrangling |
| **Local DB** | SQLite | Simple, portable, no setup |
| **ML Model** | Logistic Regression (scikit-learn) | Simple, interpretable coefficients |
| **Cloud Database** | Cloudflare D1 | SQLite at edge, generous free tier |
| **Cloud API** | Cloudflare Workers (TypeScript) | Fast, serverless, pairs with D1 |
| **Frontend** | Astro (static) | User's existing setup, fast builds |
| **Sportsbook** | DraftKings | Best historical data coverage |
| **Date Range** | 2019-2024 | Full historical odds availability |
| **Markets** | win, top_5, top_10, top_20, make_cut | Comprehensive coverage |

---

## Data Sources

All data from [DataGolf API](https://datagolf.com/api-access) (`https://feeds.datagolf.com`).

| Endpoint | Purpose | Key Fields |
|----------|---------|------------|
| `/get-schedule` | Tournament list by season | event_id, event_name, start_date |
| `/preds/pre-tournament-archive` | Historical DG predictions | dg_id, win_prob, top_5_prob, etc. |
| `/historical-odds/outrights` | Historical sportsbook odds | open_odds, close_odds, bet_outcome |
| `/historical-raw-data/rounds` | Actual results + strokes gained | finish_position, sg_total |
| `/historical-dg-rankings` | DG rankings at a point in time | dg_rank, skill_estimate |
| `/get-player-list` | Player master data | dg_id, player_name, country |

---

## Milestone 1: Data Foundation

**Goal:** Build complete historical dataset (2019-2024) locally.

### Deliverables

- `data/golf_betting.db` - SQLite database
- `src/etl/` - Python ETL scripts
- `docs/MILESTONE_1_LOG.md` - Work log

### Database Schema

```sql
-- Tournament dimension
CREATE TABLE tournaments (
    event_id INTEGER PRIMARY KEY,
    event_name TEXT,
    tour TEXT,
    start_date TEXT,
    course TEXT,
    location TEXT,
    winner_dg_id INTEGER
);

-- Player dimension
CREATE TABLE players (
    dg_id INTEGER PRIMARY KEY,
    player_name TEXT,
    country TEXT,
    country_code TEXT
);

-- DataGolf pre-tournament predictions
CREATE TABLE dg_predictions (
    id INTEGER PRIMARY KEY,
    event_id INTEGER,
    year INTEGER,
    dg_id INTEGER,
    make_cut_prob REAL,
    top_20_prob REAL,
    top_10_prob REAL,
    top_5_prob REAL,
    win_prob REAL,
    FOREIGN KEY (event_id) REFERENCES tournaments(event_id),
    FOREIGN KEY (dg_id) REFERENCES players(dg_id)
);

-- Historical sportsbook odds
CREATE TABLE market_odds (
    id INTEGER PRIMARY KEY,
    event_id INTEGER,
    year INTEGER,
    dg_id INTEGER,
    market TEXT,  -- win, top_5, top_10, top_20, make_cut
    book TEXT,
    open_odds REAL,
    close_odds REAL,
    bet_outcome INTEGER,  -- 1=win, 0=loss
    FOREIGN KEY (event_id) REFERENCES tournaments(event_id),
    FOREIGN KEY (dg_id) REFERENCES players(dg_id)
);

-- Tournament results
CREATE TABLE results (
    id INTEGER PRIMARY KEY,
    event_id INTEGER,
    year INTEGER,
    dg_id INTEGER,
    finish_position TEXT,
    total_strokes INTEGER,
    sg_total REAL,
    sg_ott REAL,
    sg_app REAL,
    sg_arg REAL,
    sg_putt REAL,
    FOREIGN KEY (event_id) REFERENCES tournaments(event_id),
    FOREIGN KEY (dg_id) REFERENCES players(dg_id)
);

-- Historical DG rankings
CREATE TABLE rankings (
    id INTEGER PRIMARY KEY,
    date TEXT,
    dg_id INTEGER,
    dg_rank INTEGER,
    skill_estimate REAL,
    FOREIGN KEY (dg_id) REFERENCES players(dg_id)
);
```

### Validation Queries

```sql
-- Should return ~270 tournaments (45/year * 6 years)
SELECT COUNT(*) FROM tournaments;

-- Should return ~40,000+ player-tournament combinations
SELECT COUNT(*) FROM dg_predictions;

-- Should have odds for each tournament-player-market
SELECT market, COUNT(*) FROM market_odds GROUP BY market;
```

### Tasks

| # | Task | Est. Time |
|---|------|-----------|
| 1.1 | Set up project structure, requirements.txt | 10 min |
| 1.2 | Build ETL for tournaments + players | 30 min |
| 1.3 | Build ETL for DG predictions archive | 30 min |
| 1.4 | Build ETL for historical odds | 30 min |
| 1.5 | Build ETL for results + rankings | 30 min |
| 1.6 | Validate database, write MILESTONE_1_LOG.md | 15 min |

**STOP POINT 1:** Validate data before proceeding to model.

---

## Milestone 2: Feature Engineering + Models

**Goal:** Create features, train ML model, export for D1.

### Deliverables

- `src/model/features.py` - Feature engineering
- `src/model/train.py` - Train logistic regression
- `data/backtest_data.sql` - D1 export
- `data/ml_coefficients.json` - Trained model weights
- `docs/MILESTONE_2_LOG.md` - Work log

### Features (5-8)

All features normalized to 0-1 scale for fair weighting.

| Feature | Description | Calculation |
|---------|-------------|-------------|
| `value_edge` | DG prob - implied prob | Core signal: where DG disagrees with market |
| `dg_rank_pct` | DG ranking percentile | rank / max_rank (lower = better) |
| `recent_form` | Avg finish in last 5 events | Percentile of avg finish |
| `course_history` | Past performance at course | Avg finish if 2+ rounds, else null |
| `sg_total` | Strokes gained (recent) | Normalized SG from recent events |
| `field_strength` | Avg DG rank of field | Weak field = opportunity |

### Two Model Approaches

**1. Weighted Scoring (User-Adjustable)**

```python
score = (
    w_value_edge * value_edge +
    w_dg_rank * (1 - dg_rank_pct) +  # Invert so higher = better
    w_recent_form * recent_form +
    w_course_history * course_history +
    w_sg_total * sg_total +
    w_field_strength * (1 - field_strength)
)

if score > threshold:
    place_bet()
```

**2. ML Model (Pre-Trained)**

```python
from sklearn.linear_model import LogisticRegression

# Train on historical data
X = df[['value_edge', 'dg_rank_pct', 'recent_form', ...]]
y = df['bet_outcome']  # 1 = bet won, 0 = bet lost

model = LogisticRegression()
model.fit(X_train, y_train)

# Export coefficients for Worker
coefficients = dict(zip(feature_names, model.coef_[0]))
# Example: {"value_edge": 0.847, "dg_rank_pct": -0.156, ...}
```

### Export Schema for D1

```sql
-- Precomputed features per player-tournament-market
CREATE TABLE backtest_features (
    id INTEGER PRIMARY KEY,
    event_id INTEGER,
    event_name TEXT,
    event_date TEXT,
    dg_id INTEGER,
    player_name TEXT,
    market TEXT,
    -- Normalized features
    value_edge REAL,
    dg_rank_pct REAL,
    recent_form REAL,
    course_history REAL,
    sg_total REAL,
    field_strength REAL,
    -- Odds
    open_odds REAL,
    close_odds REAL,
    implied_prob REAL,
    -- Outcome
    bet_outcome INTEGER
);

-- ML coefficients
CREATE TABLE ml_model (
    feature_name TEXT PRIMARY KEY,
    coefficient REAL
);
```

### Tasks

| # | Task | Est. Time |
|---|------|-----------|
| 2.1 | Feature engineering pipeline | 45 min |
| 2.2 | Train logistic regression, evaluate | 30 min |
| 2.3 | Export to SQL + JSON | 20 min |
| 2.4 | Write MILESTONE_2_LOG.md | 15 min |

**STOP POINT 2:** Review model metrics before deployment.

---

## Milestone 3: Cloudflare Deployment

**Goal:** Deploy interactive backtest UI with model comparison.

### Deliverables

- `workers/` - Cloudflare Worker API
- `frontend/` - Astro project
- `wrangler.toml` - Cloudflare config
- `docs/MILESTONE_3_LOG.md` - Deployment guide

### Worker API

**Endpoint:** `GET /api/backtest`

**Query Parameters:**

| Param | Type | Description |
|-------|------|-------------|
| `mode` | string | `"weighted"` or `"ml"` |
| `market` | string | `"win"`, `"top_5"`, `"top_10"`, `"top_20"`, `"make_cut"` |
| `threshold` | number | Score threshold to place bet (default 0.5) |
| `min_odds` | number | Minimum American odds (default +200) |
| `year_start` | number | Start year (default 2019) |
| `year_end` | number | End year (default 2024) |
| `w_value_edge` | number | Weight for value_edge (weighted mode only) |
| `w_dg_rank` | number | Weight for dg_rank_pct |
| `w_recent_form` | number | Weight for recent_form |
| `w_course_history` | number | Weight for course_history |
| `w_sg_total` | number | Weight for sg_total |
| `w_field_strength` | number | Weight for field_strength |

**Response:**

```json
{
  "mode": "weighted",
  "market": "win",
  "roi": 14.2,
  "win_rate": 0.081,
  "total_bets": 312,
  "total_wagered": 31200,
  "profit": 4430,
  "bets": [
    {
      "event_name": "Masters 2024",
      "event_date": "2024-04-11",
      "player_name": "Scheffler, Scottie",
      "odds": 550,
      "score": 0.72,
      "outcome": "win",
      "profit": 550
    }
  ]
}
```

### Astro UI Components

```
frontend/src/
├── layouts/
│   └── Layout.astro           # Base layout
├── pages/
│   └── index.astro            # Main backtest page
├── components/
│   ├── ModelToggle.astro      # Switch weighted/ML
│   ├── MarketSelect.astro     # Dropdown for market
│   ├── WeightSliders.astro    # Adjust feature weights
│   ├── FiltersPanel.astro     # Year range, min odds
│   ├── BacktestResults.astro  # ROI, win rate, profit
│   ├── BetsTable.astro        # List of bets placed
│   ├── ComparisonView.astro   # Side-by-side weighted vs ML
│   └── ProfitChart.astro      # Cumulative profit chart
└── styles/
    └── global.css
```

### UI Mockup

```
┌──────────────────────────────────────────────────────────────────────────┐
│  🏌️ GOLF BETTING BACKTEST                                               │
├──────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  Market: [Win ▼]    Years: [2019] to [2024]    Min Odds: [+200]         │
│                                                                          │
│  ┌─────────────────────────────┐  ┌─────────────────────────────┐       │
│  │ ○ WEIGHTED SCORING          │  │ ○ ML MODEL                   │       │
│  │                             │  │                              │       │
│  │ value_edge    [====|====]   │  │ value_edge:    0.847        │       │
│  │ dg_rank       [===|=====]   │  │ dg_rank:      -0.156        │       │
│  │ recent_form   [=====|===]   │  │ recent_form:   0.312        │       │
│  │ course_hist   [==|======]   │  │ course_hist:   0.089        │       │
│  │ sg_total      [====|====]   │  │ sg_total:      0.445        │       │
│  │ field_str     [===|=====]   │  │ field_str:    -0.201        │       │
│  │                             │  │                              │       │
│  │ Threshold: [0.5]            │  │ Threshold: [0.5]            │       │
│  └─────────────────────────────┘  └─────────────────────────────┘       │
│                                                                          │
│                    [ RUN BACKTEST ]                                      │
│                                                                          │
│  ═══════════════════════════════════════════════════════════════════    │
│                                                                          │
│  ┌─────────────────────────────┐  ┌─────────────────────────────┐       │
│  │ WEIGHTED RESULTS            │  │ ML RESULTS                   │       │
│  │                             │  │                              │       │
│  │ ROI:        +14.2%          │  │ ROI:        +11.8%          │       │
│  │ Win Rate:   8.1%            │  │ Win Rate:   7.4%            │       │
│  │ Total Bets: 312             │  │ Total Bets: 287             │       │
│  │ Profit:     $4,430          │  │ Profit:     $3,385          │       │
│  │                             │  │                              │       │
│  │ ✅ You beat ML by 2.4%!     │  │                              │       │
│  └─────────────────────────────┘  └─────────────────────────────┘       │
│                                                                          │
│  [Cumulative Profit Chart]                                               │
│   $5k │          ╱──────                                                │
│   $4k │        ╱                                                        │
│   $3k │      ╱                                                          │
│   $2k │    ╱                                                            │
│   $1k │  ╱                                                              │
│    $0 │╱                                                                │
│       └────────────────────────────                                      │
│        2019   2020   2021   2022   2023   2024                          │
│                                                                          │
└──────────────────────────────────────────────────────────────────────────┘
```

### Tasks

| # | Task | Est. Time |
|---|------|-----------|
| 3.1 | Set up D1, import data | 20 min |
| 3.2 | Build Worker API (both modes) | 60 min |
| 3.3 | Build Astro frontend | 60 min |
| 3.4 | Deploy to Pages, test | 20 min |
| 3.5 | Write MILESTONE_3_LOG.md | 15 min |

**STOP POINT 3:** Project complete.

---

## File Structure

```
theTOUR/
├── .env                          # MY_API_KEY (local only)
├── .gitignore
├── dg_endpoints                  # API reference
├── README.md
├── requirements.txt              # Python dependencies
│
├── data/
│   ├── golf_betting.db           # Local SQLite
│   ├── backtest_data.sql         # D1 export
│   └── ml_coefficients.json      # ML model weights
│
├── src/
│   ├── etl/
│   │   ├── __init__.py
│   │   ├── config.py             # API config
│   │   ├── fetch_data.py         # API fetching
│   │   └── build_database.py     # DB creation
│   ├── model/
│   │   ├── __init__.py
│   │   ├── features.py           # Feature engineering
│   │   ├── train.py              # ML training
│   │   └── export_d1.py          # Export scripts
│   └── validate.py               # Validation queries
│
├── workers/
│   ├── src/
│   │   ├── index.ts              # Worker entry
│   │   ├── backtest.ts           # Backtest logic
│   │   └── types.ts              # TypeScript types
│   ├── package.json
│   ├── tsconfig.json
│   └── wrangler.toml
│
├── frontend/
│   ├── astro.config.mjs
│   ├── package.json
│   ├── src/
│   │   ├── layouts/
│   │   ├── pages/
│   │   ├── components/
│   │   └── styles/
│   └── public/
│
└── docs/
    ├── PROJECT_PLAN.md           # This file
    ├── MILESTONE_1_LOG.md
    ├── MILESTONE_2_LOG.md
    └── MILESTONE_3_LOG.md
```

---

## Resume Points

If context is lost, a future agent can resume using these prompts:

### After Milestone 1
> Read `docs/MILESTONE_1_LOG.md` and `docs/PROJECT_PLAN.md`. The database is at `data/golf_betting.db`. Continue with Milestone 2: feature engineering and ML model training.

### After Milestone 2
> Read `docs/MILESTONE_2_LOG.md` and `docs/PROJECT_PLAN.md`. The D1 export is at `data/backtest_data.sql`, ML coefficients at `data/ml_coefficients.json`. Continue with Milestone 3: Cloudflare deployment.

### After Milestone 3
> Project is complete. Read `docs/MILESTONE_3_LOG.md` for deployment details and usage instructions.

---

## Appendix: API Endpoints

Full reference in `dg_endpoints` file. Key endpoints for this project:

```bash
# Tournament schedule
curl "https://feeds.datagolf.com/get-schedule?tour=pga&season=2024&file_format=csv&key=${MY_API_KEY}"

# Historical DG predictions
curl "https://feeds.datagolf.com/preds/pre-tournament-archive?event_id=16&year=2024&file_format=csv&key=${MY_API_KEY}"

# Historical sportsbook odds
curl "https://feeds.datagolf.com/historical-odds/outrights?tour=pga&event_id=16&year=2024&market=win&book=draftkings&file_format=csv&key=${MY_API_KEY}"

# Tournament results
curl "https://feeds.datagolf.com/historical-raw-data/rounds?tour=pga&event_id=16&year=2024&file_format=csv&key=${MY_API_KEY}"

# Historical rankings
curl "https://feeds.datagolf.com/historical-dg-rankings?date=2024-01-04&file_format=csv&key=${MY_API_KEY}"

# Player list
curl "https://feeds.datagolf.com/get-player-list?file_format=csv&key=${MY_API_KEY}"
```

---

## Cloudflare Deployment Commands

```bash
# Install Wrangler CLI
npm install -g wrangler

# Login to Cloudflare
wrangler login

# Create D1 database
wrangler d1 create golf-betting

# Update wrangler.toml with database_id from above command

# Import data to D1
cd workers
npm install
wrangler d1 execute DB --remote --file ../data/backtest_data.sql

# Deploy Worker
wrangler deploy

# Build and deploy Astro frontend
cd ../frontend && npm run build && wrangler pages deploy ./dist
```

---

*Plan created: January 2026*  
*Last updated: January 2026*
