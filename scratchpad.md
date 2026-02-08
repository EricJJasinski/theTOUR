# Scratchpad - First Big Refactor

## Changelog
### 2026-02-08 - Issue #2 Execution (Plan #3)
- Executed `docs/Plans/Plan #3 - Live Leaderboard Plan.md` across ETL, model export, worker API, frontend, tests, and runbook docs.
- ETL/data updates:
  - Added `live_leaderboard` table and indexes in `src/etl/build_database.py`.
  - Added leaderboard derivation + upsert flow from rounds feed in `load_live_leaderboard_for_event(...)`.
  - Extended `src/etl/refresh_live_board_data.py` to refresh leaderboard rows alongside predictions/odds.
  - Added leaderboard integrity/null-rate checks in `src/model/validate_integrity.py`.
- Weekly artifact updates:
  - `src/model/build_weekly_board.py` now joins leaderboard + odds freshness fields into board rows and current-event metadata.
  - `src/model/export_weekly_d1.py` schema now includes:
    - row fields: `leaderboard_position`, `leaderboard_score_to_par`, `leaderboard_round_status`, `leaderboard_source_ts`, `odds_source_ts`
    - weekly meta keys: `current_event_odds_source_ts`, `current_event_leaderboard_source_ts`, `current_event_has_live_leaderboard`
- Worker/API updates:
  - `workers/src/index.ts` now returns leaderboard/freshness fields in `/api/board` + `/api/board/adjust` payloads.
  - `/api/week/current` and `/api/week/events` now include freshness/live-availability metadata.
- Frontend `/golf` updates:
  - Added leaderboard columns (`Pos`, `To Par`, `Round`) with explicit `n/a` fallback rendering.
  - Added event metadata freshness chips for leaderboard and odds sources.
  - Preserved search/sort/slider behavior; added parser-backed sorting for position/to-par.
- Tooling/testing updates:
  - Expanded `frontend/src/lib/board.test.ts` to 13 tests including leaderboard fallback/sort behavior.
  - Added `@cloudflare/workers-types` and updated `workers/tsconfig.json` types target to `@cloudflare/workers-types/latest` for local type-checking.
- Validation completed:
  - `python3 -m src.etl.refresh_live_board_data` (leaderboard upserted)
  - `python3 -m src.model.validate_integrity`
  - `python3 -m src.model.build_weekly_board`
  - `python3 -m src.model.export_weekly_d1`
  - `cd frontend && npm run test`
  - `cd frontend && npm run build`
  - `cd workers && npx tsc --noEmit`
  - Local worker endpoint smoke checks passed for `/api/week/current`, `/api/week/events`, `/api/board`, `/api/board/adjust`.
- Final behavior adjustment + deploy sync:
  - Enforced non-active tournament fallback: leaderboard fields are now nulled in weekly board rows unless tournament status is active/live/in-progress.
  - Revalidated non-active API behavior: completed 2026 events now return `has_live_leaderboard: false` and null leaderboard row fields (frontend shows `n/a`).
  - Simulated active-event path by overriding status in a copied local DB; confirmed populated leaderboard context and active selection mode.
  - Executed remote D1 import with updated `data/weekly_board.sql` so remote schema includes leaderboard/freshness columns.
- Final verification + endpoint audit:
  - Verified remote D1 `weekly_meta` now points at `WM Phoenix Open` (`event_id=3`, `selection_mode=active`, `has_live_leaderboard=1`).
  - Verified weekly export artifact has live leaderboard fields for active event and null fallback for non-active events.
  - Audited DataGolf live endpoints and confirmed there is no websocket/live-stream transport; integration remains poll-based via `preds/in-play`, `preds/pre-tournament`, `preds/live-tournament-stats`, `field-updates`, and `betting-tools/outrights`.

### 2026-02-08 - Issue #2 Plan Source of Truth
- Added `docs/Plans/Plan #3 - Live Leaderboard Plan.md` with a full execution plan derived from `docs/Issues/2. Live_leaderboard_and_pre_round_odds.md`.
- Declared `docs/Plans/Plan #3 - Live Leaderboard Plan.md` as the source of truth for Issue #2 TODO status and implementation notes/current thinking.
- Updated `README.md` roadmap references to include the new Issue #2 plan tracker.

### 2026-02-08 - Issue Planning
- Added `docs/Plans/Issue #1 Plan.md` as the execution and progress-tracking source of truth for player board usability work.
- Added `docs/Issues/2. Live_leaderboard_and_pre_round_odds.md` to capture the requested live leaderboard + pre-round odds follow-up scope.
- Locked scope split:
  - Issue #1 = board UX/clarity/search/sort/odds formatting/testing.
  - Issue #2 = live leaderboard and pre-round odds data/API/UI expansion.

### 2026-02-08 - Issue #1 Execution
- Implemented Issue #1 items 1-10 and 12 in `docs/Plans/Issue #1 Plan.md`.
- Backend/API updates:
  - `src/model/export_weekly_d1.py` now exports `current_event_selection_mode`.
  - `workers/src/index.ts` now returns `selection_mode` via `/api/week/current`.
- Frontend `/golf` updates:
  - Removed API Base URL input and Snapshot badge.
  - Added player search, sortable columns, American odds formatting, and factor-stat columns.
  - Added client-side utility module + tests:
    - `frontend/src/lib/board.ts`
    - `frontend/src/lib/board.test.ts`
- Verification:
  - `npm install` in `frontend/` passed.
  - `npm run test` in `frontend/` passed (`9` tests).
  - `npm run build` in `frontend/` passed.
  - Manual smoke checks passed with local worker/frontend servers (via HTTP verification of `/golf`, `/api/week/current`, `/api/board/adjust`).

### 2026-02-08 - Issue #1 Regression Fixes
- Fixed frontend `/golf` runtime error (`/lib/board` 404) by removing unresolved inline module import in `frontend/src/pages/golf.astro`.
- Upgraded worker tooling to Wrangler v4 in `workers/package.json` (`wrangler@^4.63.0`).
- Verified local runtime after fixes:
  - Frontend `/golf` serves without unresolved board import path.
  - Worker runs with Wrangler v4 (no critical v3 upgrade warning).
- Process preference captured: prioritize full-stack frontend+backend runtime validation before declaring completion.
- Issue #1 tracker policy updated: keep a final unchecked sign-off item until user visual browser validation is complete.

### 2026-02-08 - Issue #1 Sign-Off + #1a Planning
- Marked Issue #1 item 11 complete after user-confirmed manual browser validation.
- Issue #1 now marked complete in `docs/Plans/Issue #1 Plan.md`.
- Added `docs/Plans/Issue #1a Plan.md` with detailed UI polish planning steps.
- Included explicit external research recommendations for UI inspiration/pattern benchmarking.

## Today (2026-02-08)
- Executing the first_big_refactor plan to deliver a functional weekly model UI.
- Prioritized blocking work first: data integrity/leakage fixes in feature pipelines.
- Confirmed current state: `frontend/` and `workers/` were empty and needed full scaffolding.

## Open TODOs
- [x] Patch `features_alpha.py` to prevent cross-year join inflation.
- [x] Patch `features_advanced.py` to remove future leakage in course-fit feature generation.
- [x] Add integrity gate script for duplicates and advanced feature coverage.
- [ ] Regenerate feature files and model artifacts from patched scripts.
- [ ] Build weekly board snapshot dataset and D1 export for UI APIs.
- [ ] Scaffold Cloudflare Worker API endpoints (`/api/models`, `/api/week/current`, `/api/board`, `/api/board/adjust`, `/api/factors`).
- [ ] Scaffold frontend UI with model dropdown, market selector, factor sliders, and player board.
- [ ] Validate end-to-end behavior with local runbook and smoke tests.
- [x] Execute `docs/Plans/Issue #1 Plan.md` and track progress in-file.
- [x] Complete Issue #1 item 11: user manual browser sign-off on `/golf`.
- [ ] Execute `docs/Plans/Issue #1a Plan.md` for visual/UI polish.
- [x] Run `frontend` tests once `vitest` can be installed in the environment.
- [x] Create Issue #2 source-of-truth execution plan at `docs/Plans/Plan #3 - Live Leaderboard Plan.md`.
- [x] Implement Issue #2 from `docs/Issues/2. Live_leaderboard_and_pre_round_odds.md` after Issue #1 ships.
- [x] Issue #2 final sign-off: active + non-active behavior validated via API/export checks (`n/a` fallback semantics and freshness messaging fields confirmed).

## Blocked
- Advanced features currently all null in existing artifact due missing start_date history in source data; fallback temporal sort logic has been introduced but artifacts still need regeneration.

## Learnings
- Existing `features_alpha.csv` and `features_advanced.csv` had large duplicate-key inflation on `(event_id, year, dg_id, market)`.
- `start_date` coverage in historical data is effectively 0%, so robust fallback ordering is required.
- Course profile computation in advanced features previously had lookahead leakage; now must use strictly prior events.

## Decisions (temp)
- Keep canonical odds source as DraftKings close for v1.
- Keep model sliders as post-model contribution multipliers (no live retraining).
- Use `event_sort_key = year * 10000 + event_id` fallback when `start_date` is unavailable.

## Next Session Start
1. Rebuild `features_alpha.csv` and `features_advanced.csv` from patched scripts.
2. Re-run integrity checks and confirm zero duplicate key rows.
3. Generate weekly board artifacts and wire Worker + frontend.

## Progress Update (2026-02-08)
- Rebuilt `features_alpha.csv` after cross-year join fixes.
- Rebuilt `features_advanced.csv` with patched temporal logic (and proxy fallback path when schedule dates are missing).
- Added `src/model/validate_integrity.py`; checks now pass.
- Added weekly board generation pipeline:
  - `src/model/build_weekly_board.py`
  - `src/model/export_weekly_d1.py`
- Generated new artifacts:
  - `data/current_week_board.csv`
  - `data/model_artifacts.json`
  - `data/weekly_board.sql`
- Scaffolded full Worker API in `workers/`.
- Scaffolded full Astro frontend in `frontend/`.

## Remaining TODOs
- [ ] Create D1 database + import `data/weekly_board.sql`.
- [ ] Run local worker and frontend servers, then perform manual UI smoke pass.
- [ ] Deploy worker/pages to production Cloudflare account.

## Live-week Selection Update (2026-02-08)
- Added live-board event selection priority in `src/model/build_weekly_board.py`:
  1) active event
  2) next upcoming event
  3) latest available current-season event
  4) historical fallback only if no current-season rows exist
- Added targeted live refresh script: `src/etl/refresh_live_board_data.py`.
- Fixed ETL identifier correctness in `src/etl/build_database.py` by forcing requested `event_id/year` on prediction/odds inserts.
- Fixed missing commit in live refresh script (data previously fetched but not persisted).
- Remote D1 weekly meta now points at 2026 event (`Farmers Insurance Open`).

## Compact Session Handoff (Non-Auth/Non-CLI Setup)
### Requirements Added
- Tournament must be user-selectable from UI (not hardcoded single event).
- Board should prefer active/next tournament data when available.
- Keep sliders as post-model adjustment controls.

### Patterns Added
- Run integrity checks before rebuilding weekly artifacts:
  - `python -m src.model.validate_integrity`
- Refresh live data before weekly build when you need current season updates:
  - `python -m src.etl.refresh_live_board_data`
- Rebuild + export weekly board:
  - `python -m src.model.build_weekly_board`
  - `python -m src.model.export_weekly_d1`

### Completed
- Data leakage/duplication fixes applied.
- Worker API + Astro UI scaffolds implemented.
- Tournament dropdown + multi-event weekly dataset implemented.
- Route separation fixed: golf app moved to `/golf`.

### Open Items
- Add selection-mode indicator in UI (`active/next/latest/fallback`).
- Improve schedule/date/status completeness for broader seasonal coverage.
- Add regression tests for empty controls and tournament-switch behavior.
