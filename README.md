# theTOUR - Golf Betting Analytics Platform

A platform to backtest golf betting strategies using historical DataGolf predictions and sportsbook odds.

## Features

- **Historical Data Pipeline:** ETL from DataGolf API (2019-2024)
- **Two Model Approaches:** 
  - Weighted scoring (manually adjustable)
  - ML model (pre-trained logistic regression)
- **Interactive Backtest UI:** Compare models side-by-side
- **Cloudflare Deployment:** D1 database + Workers API + Astro on Pages

## Quick Start

### 1. Setup

```bash
# Clone and enter directory
cd theTOUR

# Create virtual environment
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install dependencies
pip install -r requirements.txt

# Set up API key
echo "MY_API_KEY=your_datagolf_api_key" > .env
```

### 2. Build Database (Milestone 1)

```bash
python -m src.etl.build_database
```

### 3. Train Model (Milestone 2)

```bash
python -m src.model.train
python -m src.model.export_d1
```

### 4. Deploy to Cloudflare (Milestone 3)

```bash
# Install Wrangler
npm install -g wrangler
wrangler login

# Create D1 and copy the returned `database_id` into workers/wrangler.toml
wrangler d1 create golf-betting

# Deploy
cd workers && npm install && npm run d1:import:backtest && npm run deploy
cd ../frontend && npm run build && wrangler pages deploy ./dist
```

## Weekly UI (Model + Sliders)

This repo now includes a current-week board pipeline and UI scaffold with:
- Model dropdown (`Alpha LR`, `Advanced LR`, `XGBoost`)
- Market selector (`win`, `top_5`, `top_10`, `top_20`, `make_cut`)
- Factor sliders with live adjusted probability/edge/rank output
- Player-name search and sortable player board columns
- American-odds display formatting in board output
- Expanded factor-stat columns for model transparency
- Live leaderboard context fields (`position`, `score to par`, `round status`) with explicit `n/a` fallbacks
- Freshness metadata for leaderboard and odds sources in API payloads and `/golf` event metadata

Current planned board requirements and roadmap are tracked in:
- `docs/Issues/1. Player_board_improvements.md`
- `docs/Plans/Issue #1 Plan.md` (implementation and progress tracker)
- `docs/Plans/Issue #1a Plan.md` (visual/UI polish planning)
- `docs/Issues/2. Live_leaderboard_and_pre_round_odds.md` (follow-up scope)
- `docs/Plans/Plan #3 - Live Leaderboard Plan.md` (Issue #2 execution tracker and source of truth for TODO status/notes)

### 1) Refresh live board data (leaderboard + odds) before weekly rebuild

```bash
python -m src.etl.refresh_live_board_data
```

Notes:
- This updates current/next-season tournament rows without a full historical rebuild.
- Live refresh pulls current-event context from DataGolf live feeds:
  - predictions: `preds/in-play` (active) or `preds/pre-tournament` (upcoming)
  - odds: `betting-tools/outrights` (with fair-odds fallback when parsing is empty)
  - leaderboard context: `historical-raw-data/rounds` with `preds/in-play` fallback for active events
- `live_leaderboard` is keyed by `(event_id, year, dg_id)` and captures:
  - `leaderboard_position`
  - `leaderboard_score_to_par`
  - `leaderboard_round_status`
  - `source_ts`

### 2) Rebuild weekly artifacts

```bash
python -m src.model.features_alpha
python -m src.model.features_advanced
python -m src.model.validate_integrity
python -m src.model.build_weekly_board
python -m src.model.export_weekly_d1
```

Outputs:
- `data/current_week_board.csv`
- `data/model_artifacts.json`
- `data/weekly_board.sql`

### 3) Load weekly board into D1

```bash
cd workers
npm install
npm run d1:list
npm run d1:import:weekly
```

### 4) Run API + frontend locally

In one terminal:
```bash
cd workers
npm install
npm run dev
```

In a second terminal:
```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:4321/golf`.

API base behavior for `/golf`:
- If `PUBLIC_API_BASE_URL` is set at frontend build/runtime, requests use that base.
- Otherwise, localhost dev falls back to `http://127.0.0.1:8787`.
- In hosted environments, requests default to same-origin paths (`/api/...`).

## Project Structure

```
theTOUR/
├── data/               # SQLite DB and exports
├── src/
│   ├── etl/            # Data extraction scripts
│   └── model/          # Feature engineering and ML
├── workers/            # Cloudflare Worker API
├── frontend/           # Astro UI
└── docs/               # Project plan and logs
```

## Documentation

- [Project Plan](docs/PROJECT_PLAN.md) - Full architecture and milestones
- [API Reference](dg_endpoints) - DataGolf API endpoints

## License

Private project.
