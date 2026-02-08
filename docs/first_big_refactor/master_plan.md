# Master Plan - First Big Refactor

## Goal
Ship a production-ready weekly betting board UI where users can:
1. Select model from dropdown.
2. Select market (Outright / Top 5 / Top 10 / Top 20 / Make Cut).
3. Tune model factor sliders.
4. Instantly see player rank/edge changes for the selected week.

## Product Intent
- Primary mode: This Week Board.
- Secondary mode: lightweight historical context.
- Interaction priority: low-latency slider feedback with transparent factor impact.

## Decision Log
### Why data-integrity first
- UI trust depends on correct probability/edge inputs.
- Current artifacts contained duplicate keys and temporal leakage.
- Refactor begins with deterministic prevention and validation gates.

### Slider logic
- Sliders are post-model multipliers over feature contributions.
- Preserves fixed trained models while enabling interpretable exploration.
- Avoids expensive live retraining loop.

### Model set in dropdown (v1)
- Alpha LR
- Advanced LR
- XGBoost

## Architecture
1. Python pipeline produces validated feature/model artifacts.
2. Export script builds weekly board tables for D1.
3. Cloudflare Worker API serves model metadata + board data + adjusted outputs.
4. Frontend renders controls and table; sends adjustment payloads to API.

## Data Contracts
### `model_registry`
- `model_key` (pk)
- `display_name`
- `model_type`
- `artifact_version`
- `feature_set_version`
- `active`

### `factor_catalog`
- `factor_key` (pk)
- `display_name`
- `description`
- `min_value`
- `max_value`
- `default_value`
- `sort_order`

### `weekly_player_market_features`
- `event_id`, `year`, `market`, `dg_id` (composite key)
- `event_name`, `start_date`, `player_name`
- `odds_used`, `implied_prob`
- factor columns
- base probabilities by model

## API Specs
- `GET /api/models`
- `GET /api/week/current`
- `GET /api/factors?model=...`
- `GET /api/board?event_id=...&market=...&model=...`
- `POST /api/board/adjust`

## Scoring Logic
1. Start with `p_base` from selected model.
2. Convert to logit `z_base`.
3. Apply additive contribution deltas from slider*feature terms.
4. Convert back to probability `p_adj` with sigmoid.
5. Compute `edge_base`, `edge_adj`, `edge_delta`.
6. Re-rank by adjusted edge.

## Risk Register
- Duplicate joins inflate rows -> enforce uniqueness checks.
- Missing event dates break temporal features -> fallback key and explicit warnings.
- Slider confusion -> include “why changed” explanation per player.
- Artifact drift -> include artifact versions in API responses.

## Rollout Steps
1. Integrity patch + artifact rebuild.
2. Weekly board export and schema migration.
3. Worker API implementation.
4. Frontend implementation.
5. Smoke testing + deployment.

## Acceptance Criteria
- User can switch among models and markets.
- Slider movement updates odds edge/ranking output deterministically.
- Board is populated for latest available event week.
- Integrity checks pass with no duplicate feature keys.
- API and UI are deployable to Cloudflare.

## Execution Status (2026-02-08)
### Completed
- Data integrity fixes implemented in:
  - `src/model/features_alpha.py`
  - `src/model/features_advanced.py`
  - `src/model/export_d1.py`
  - `src/model/features_simple.py`
  - `src/model/features.py`
  - `src/model/features_v2.py`
- Integrity gate added: `src/model/validate_integrity.py`
- Weekly board builder added: `src/model/build_weekly_board.py`
- Weekly D1 export added: `src/model/export_weekly_d1.py`
- Cloudflare Worker scaffold added in `workers/`
- Astro frontend scaffold added in `frontend/`

### Artifacts now produced
- `data/features_alpha.csv`
- `data/features_advanced.csv`
- `data/current_week_board.csv`
- `data/model_artifacts.json`
- `data/weekly_board.sql`

### Known caveat
- Course/date metadata coverage from source schedule is currently incomplete (`start_date` null in present DB snapshot), so advanced feature generation includes fallback logic to keep the board functional.

## Event Selection Logic (Implemented)
Weekly board event selection now uses:
1. Active tournament (if available in odds+predictions snapshot)
2. Next upcoming tournament (if available)
3. Latest available tournament in current season
4. Historical fallback only when no current-season rows are present

## ETL Reliability Fixes (Implemented)
- `load_predictions_for_event` and `load_odds_for_event` now force `event_id/year` from request context.
- `refresh_live_board_data` now commits writes explicitly.
- `load_tournaments` now attempts schedule enrichment for start dates/status metadata.
