# Issue #1 Plan - Player Board Usability and Clarity

## Purpose
Implement the player board improvements from `docs/Issues/1. Player_board_improvements.md` and use this file as the execution and progress tracking source of truth.

## Scope
### In Scope
- Add player-name search on the board.
- Add sortable columns for visible board fields.
- Format odds as American odds display (`+150`, `-110`, `EVEN`).
- Improve stat transparency by exposing model factor columns in the board.
- Remove user-facing API Base URL control.
- Remove Snapshot badge from the golf page.
- Preserve existing event/model/market/slider workflows.
- Add pragmatic testing coverage (targeted unit tests + manual smoke runbook).

### Out of Scope (Issue #2)
- Live in-tournament leaderboard integration.
- Live pre-round DraftKings odds refresh UX.
- New ETL/API surface for in-progress leaderboard state.

## Progress Tracker
- [x] 1. Backend metadata: expose `selection_mode` in `/api/week/current`
- [x] 2. Weekly export: include `current_event_selection_mode` in `weekly_meta`
- [x] 3. Frontend controls: remove API Base URL field
- [x] 4. Frontend header: remove Snapshot badge
- [x] 5. Board search: add case-insensitive player search
- [x] 6. Board sort: add sortable headers and asc/desc toggle
- [x] 7. Odds formatting: display as American odds strings
- [x] 8. Stat transparency: add factor columns to board table
- [x] 9. Regression-safe state flow: preserve search/sort after event/market/model/slider changes
- [x] 10. Automated tests: utility-level tests for format/search/sort
- [x] 11. Human browser sign-off on local full-stack behavior
- [x] 12. Docs updates (README + scratchpad changelog/TODO)

## Detailed Implementation Plan

### 1) Data and API metadata
1. Update `src/model/export_weekly_d1.py`:
   - Add `("current_event_selection_mode", str(current_event.get("selection_mode", "")))` to weekly meta rows.
2. Update `workers/src/index.ts`:
   - Extend `getCurrentWeek()` to select/read `current_event_selection_mode`.
   - Include `selection_mode` in returned `week` object.
3. Compatibility handling:
   - If key is absent in older D1 exports, default to empty string.

### 2) Frontend board data utilities (testable pure functions)
1. Add utility module at `frontend/src/lib/board.ts` containing:
   - `formatAmericanOdds(value: unknown): string`
   - `filterRowsByPlayer<T extends { player_name?: unknown }>(rows: T[], query: string): T[]`
   - `sortRows<T>(rows: T[], key: string, direction: "asc" | "desc", numericKeys?: Set<string>): T[]`
2. Behavior defaults:
   - Missing odds -> `"--"`.
   - `+100` represented as `"EVEN"`.
   - Search trims whitespace and does case-insensitive substring match.
   - Sort handles null/missing values by pushing them to bottom.

### 3) Golf page UI changes
1. Update `frontend/src/pages/golf.astro`:
   - Remove API Base URL input block and related event listeners/state.
   - Remove snapshot badge UI element and assignment logic.
   - Add search input control above board table.
   - Add factor columns to table:
     - `value_edge_norm`
     - `sg_total_5_norm`
     - `sg_trend_norm`
     - `sg_putt_hot_norm`
     - `field_strength_norm`
     - `sg_peak_5_norm`
     - `sg_volatility_norm`
     - `sg_weighted_recent_norm`
     - `course_history_sg_norm`
     - `course_fit_score_norm`
     - `closing_ability_norm`
   - Add sortable header interactions for all shown columns.
2. API base strategy:
   - Default to same-origin (`""`).
   - Use `PUBLIC_API_BASE_URL` when set.
   - Keep localhost fallback only for local dev ergonomics.
3. State flow:
   - Maintain canonical fetched rows in state.
   - Derive display rows by applying search then sort client-side.
   - Reapply search/sort after each board reload.

### 4) Styling
1. Update `frontend/src/styles/global.css`:
   - Add search input styling.
   - Add sortable header affordance and active direction state.
   - Preserve horizontal scroll behavior for widened table.
2. Ensure responsive behavior at existing mobile breakpoint.

### 5) Test Plan
### Automated (new lightweight frontend test harness)
1. Add Vitest to `frontend` and script in `frontend/package.json`.
2. Add tests for `frontend/src/lib/board.ts`:
   - `formatAmericanOdds` formatting matrix.
   - Search matching behavior.
   - Numeric and text sorting behavior.
   - Null handling and stable ordering on ties.

### Manual smoke checklist
1. Run worker and frontend locally:
   - `cd workers && npm run dev`
   - `cd frontend && npm run dev`
2. Validate:
   - No API Base URL input on `/golf`.
   - No snapshot badge in top bar.
   - Search filters rows by player name.
   - Clickable headers sort correctly (both directions).
   - Odds render in American format.
   - Factor columns visible via horizontal scrolling.
   - Event/model/market changes and slider adjustments still update board correctly.
   - Existing empty/error status behavior remains understandable.

## Acceptance Criteria
1. User can find a player with partial-name search in under 2 keystrokes for typical names.
2. Every table column used in UI is sortable and indicates active sort direction.
3. Odds column never shows raw decimal formatting artifacts; always valid American-style output or `--`.
4. Control panel contains only user-relevant controls (model/event/market/sliders/reset).
5. No regressions in tournament switching, market switching, model switching, and slider-adjusted ranking.
6. Automated tests for formatting/search/sort pass locally.
7. Manual smoke checklist completed and noted.

## Risks and Mitigations
1. Risk: client-side sort/search bugs when data shape changes.
   - Mitigation: isolate logic in tested utility functions.
2. Risk: missing weekly meta key in existing DB.
   - Mitigation: default fallback in worker response parsing.
3. Risk: larger table hurts usability.
   - Mitigation: preserve container scroll, sticky header, compact numeric formatting.

## Execution Notes
- This file is the progress tracking document for Issue #1.
- Log test outcomes and any deviations in-place under a dated update section during implementation.

## Post-Issue Follow-Up
- Implement Issue #2 from `docs/Issues/2. Live_leaderboard_and_pre_round_odds.md`.

## Implementation Update - 2026-02-08
### Completed this pass
- Added weekly export key `current_event_selection_mode` in `src/model/export_weekly_d1.py`.
- Exposed `selection_mode` in worker week metadata response in `workers/src/index.ts`.
- Refactored `/golf` page to remove API Base URL and Snapshot badge.
- Added client-side player search and sortable columns for board display.
- Added American odds display formatting.
- Added model factor columns to board table for contribution clarity.
- Added tested utility module:
  - `frontend/src/lib/board.ts`
  - `frontend/src/lib/board.test.ts`
- Updated frontend scripts to include test commands in `frontend/package.json`.
- Updated README API-base behavior docs.

### Verification status
- `npm run build` in `frontend/`: passed.
- `npm install` in `frontend/`: passed.
- `npm run test` in `frontend/`: passed (`9` tests).
- Full-stack runtime checks (worker + frontend dev servers): passed via local HTTP verification.
  - `/golf` loads and includes Search control.
  - `/golf` no longer includes API Base URL or Snapshot badge.
  - `/golf` no longer references unresolved `../lib/board` import (fixes prior 404).
  - `/api/week/current` responds with `selection_mode` field (fallback-safe).
  - `/api/board/adjust` returns rows with required factor columns and ranking fields.
- Worker toolchain updated to Wrangler v4 (`workers/package.json`) to remove the critical v3 update warning.
- Completion policy update: do not mark this issue complete without live frontend+backend runtime validation and user visual sign-off.

### Remaining for Issue #1 completion
- Issue #1 complete. Next focus: visual/UI quality planning in `docs/Plans/Issue #1a Plan.md`.
