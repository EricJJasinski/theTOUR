# Plan #3 - Live Leaderboard (Issue #2)

## Purpose
Implement `docs/Issues/2. Live_leaderboard_and_pre_round_odds.md`.

This planning doc is the source of truth for project TODO status for this initiative, and the place where all related notes should be stored to capture current implementation thinking.

## Scope
### In Scope
- Live leaderboard context in the board (`position`, `score_to_par`, `round_status`).
- Current pre-round DraftKings odds context with explicit source timestamps.
- ETL + data model + API + `/golf` UI updates needed to support those fields.
- Fallback behavior for events without live leaderboard coverage.

### Out of Scope
- Hole-by-hole/shot-level visuals.
- Realtime websocket push updates.
- Multi-book odds aggregation.

## Progress Tracker
- [x] 1. Confirm source field mapping for leaderboard + pre-round odds.
- [x] 2. Define data contract for `(event_id, year, dg_id)` keyed leaderboard records.
- [x] 3. Add/extend storage tables and indexes for leaderboard + timestamp fields.
- [x] 4. Extend refresh flow so leaderboard/odds updates can run without full rebuild.
- [x] 5. Wire leaderboard + freshness fields into weekly board build/export artifacts.
- [x] 6. Update Worker API responses to include leaderboard + freshness payload.
- [x] 7. Update `/golf` table columns for leaderboard context with explicit `n/a` fallbacks.
- [x] 8. Add freshness indicators in event metadata area.
- [x] 9. Preserve existing search/sort/slider behavior with new fields.
- [x] 10. Add integrity + API + frontend test coverage for new behavior.
- [x] 11. Document refresh/runbook steps for live leaderboard + odds updates.
- [x] 12. Complete active-event and non-active-event smoke validation + sign-off.

## Implementation Plan
### 1) Data Contract and Field Definitions
1. Lock canonical field names and nullability:
   - `leaderboard_position`
   - `leaderboard_score_to_par`
   - `leaderboard_round_status`
   - `leaderboard_source_ts`
   - `odds_source_ts`
2. Define fallback semantics:
   - No live data -> `n/a` rendering + explicit freshness/status indicator.
3. Document contract updates in this file as decisions are made.

### 2) Storage and Indexing
1. Extend data storage for leaderboard fields keyed by `(event_id, year, dg_id)`.
2. Add/verify indexes for board reads by event/year/market and player join keys.
3. Ensure schema updates are compatible with existing weekly board queries.

### 3) ETL and Refresh Flow
1. Extend live refresh logic to fetch leaderboard context and pre-round odds source timestamps.
2. Keep refresh runnable independently from historical rebuild.
3. Add integrity checks:
   - duplicate key detection
   - null-rate reporting for new fields
   - timestamp presence checks

### 4) Weekly Board Build and Export
1. Join leaderboard context into weekly board rows.
2. Propagate freshness fields into export SQL/artifacts.
3. Keep behavior stable when leaderboard fields are absent.

### 5) Worker API
1. Return leaderboard + freshness fields in board payloads.
2. Preserve existing response shape/compatibility for current UI controls.
3. Add fallback-safe defaults for older exports/missing values.

### 6) Frontend (`/golf`)
1. Add readable leaderboard columns to the existing board container.
2. Render explicit fallback values (`n/a`) instead of blanks.
3. Show freshness metadata near event context.
4. Keep sort/search behavior compatible with added columns.

### 7) Validation and Testing
1. ETL/data integrity checks for duplicates and null-rate reporting.
2. Worker/API tests for payload shape and fallback behavior.
3. Frontend tests for rendering, sorting, and fallback states.
4. Manual smoke pass:
   - active tournament with live data
   - non-active tournament without live data

## Acceptance Criteria
1. Active tournament shows leaderboard context for most players with available data.
2. Non-active tournament clearly communicates no live leaderboard availability.
3. Existing slider-adjusted ranking flows do not regress.
4. Refresh runbook documents live leaderboard + odds update workflow.

## Working Notes (Source-of-Truth Log)
- 2026-02-08: Plan created from Issue #2 requirements. Keep all task-level status updates and implementation notes in this file until Issue #2 is complete.
- 2026-02-08: Implemented end-to-end pipeline updates for leaderboard + freshness fields across ETL, weekly board build/export, Worker API, and `/golf` UI.
- 2026-02-08: Data contract implemented:
  - row-level fields in weekly board/API: `leaderboard_position`, `leaderboard_score_to_par`, `leaderboard_round_status`, `leaderboard_source_ts`, `odds_source_ts`
  - current event meta fields: `current_event_odds_source_ts`, `current_event_leaderboard_source_ts`, `current_event_has_live_leaderboard`
- 2026-02-08: Source mapping decision:
  - leaderboard context is derived from DataGolf `historical-raw-data/rounds` via `fetch_live_leaderboard(...)`
  - `score_to_par` is currently populated only when a compatible source column is present; for current pulled events this is null and the UI/API use explicit fallback rendering (`n/a`)
- 2026-02-08: Validation run summary:
  - `python3 -m src.etl.refresh_live_board_data` (leaderboard upserted: 423 rows)
  - `python3 -m src.model.validate_integrity` (all checks passed; leaderboard null-rate surfaced)
  - `python3 -m src.model.build_weekly_board`
  - `python3 -m src.model.export_weekly_d1`
  - `cd frontend && npm run test` (13 passing tests)
  - `cd frontend && npm run build` (pass)
  - `cd workers && npx tsc --noEmit` (pass)
  - Local worker API smoke checks passed for updated payload shape:
    - `/api/week/current`
    - `/api/week/events`
    - `/api/board`
    - `/api/board/adjust`
- 2026-02-08: Remaining item for final closure was non-active-event sign-off; now closed via final validation checks below.
- 2026-02-08: Follow-up completion work:
  - Enforced product rule that leaderboard fields are treated as unavailable for non-active tournaments by nulling leaderboard row fields unless tournament status is in `ACTIVE_STATUSES`.
  - Revalidated non-active behavior via local worker API smoke checks:
    - `/api/week/current` returns `has_live_leaderboard: false` and blank leaderboard freshness for completed events.
    - `/api/board` and `/api/board/adjust` return null leaderboard row fields for completed events (UI renders `n/a`).
  - Revalidated active behavior via local simulation:
    - temporary copied DB with tournament status overridden to `active` yields `selection_mode: active`, non-empty leaderboard freshness, and populated leaderboard rows for selected active event.
  - Executed remote D1 import of regenerated `data/weekly_board.sql`.
  - Remote verification query for `weekly_meta` leaderboard keys succeeded; repeated remote row-level verification hit intermittent `fetch failed` from Wrangler transport in this environment.
- 2026-02-08: Final validation/sign-off closure:
  - Local API smoke checks confirm active-event behavior:
    - `/api/week/current` returns `event_id: 3`, `WM Phoenix Open`, `selection_mode: active`, and non-empty leaderboard/odds freshness timestamps.
    - `/api/board?event_id=3&year=2026&market=win...` returns populated leaderboard fields.
  - Export artifact validation confirms non-active fallback behavior:
    - In `data/weekly_board.sql`, non-active 2026 events (`event_id` 2, 4, 6) have no leaderboard rows populated (`has_live_leaderboard=0` semantics).
    - Active event (`event_id` 3) includes populated leaderboard context and freshness timestamps.
  - Remote D1 `weekly_meta` verification confirms deployed current-week state:
    - `current_event_name=WM Phoenix Open`
    - `current_event_selection_mode=active`
    - `current_event_has_live_leaderboard=1`
