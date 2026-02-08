# Issue #1a Plan - Golf UI Visual Polish

## Purpose
Raise the visual quality, information hierarchy, and perceived product polish of `/golf` without changing core board functionality from Issue #1.

## Outcome Targets
1. Stronger first impression (intentional, premium, sports-analytics look).
2. Clearer hierarchy between controls, event context, and board insights.
3. Better table readability for dense numeric columns.
4. Mobile and desktop both feel designed, not just responsive.

## Scope
### In Scope
- Visual design system upgrades (tokens, spacing, typography, color roles).
- Layout and component polish for controls panel, event meta, and board table.
- Interaction polish (hover/focus/active states, sort/search affordances, loading/error states).
- Accessibility and readability improvements tied to visual design.

### Out of Scope
- Model logic changes.
- API contract changes unrelated to UI presentation.
- Leaderboard data model work (tracked in Issue #2).

## Planning Steps

### 1) Current UI Audit
1. Capture desktop and mobile screenshots of `/golf` at key states:
   - initial load
   - loaded board
   - filtered search
   - sorted column
2. Grade current UI against a rubric (1-5) for:
   - visual hierarchy
   - density/readability
   - contrast/accessibility
   - interaction clarity
   - brand distinctiveness
3. Produce a short gap list with concrete examples tied to elements in `frontend/src/pages/golf.astro` and `frontend/src/styles/global.css`.

### 2) External Reference Research (Recommended)
1. Gather 10-15 references split across:
   - sports books/odds UIs
   - fantasy sports dashboards
   - financial/trading tables (high-density data presentation)
   - premium analytics SaaS control panels
2. Suggested sources:
   - DraftKings Sportsbook (web UI patterns)
   - FanDuel Sportsbook (odds and market hierarchy)
   - DataGolf (golf analytics information design)
   - ESPN golf leaderboard pages
   - Dribbble and Mobbin (dashboard table and filter patterns)
3. Extract reusable patterns, not direct copies:
   - table header treatment
   - sticky row/column behavior
   - chip/badge styles for status
   - control grouping and spacing rhythm
4. Save findings as a compact pattern board in this file (or linked doc) with:
   - what to adopt
   - what to avoid
   - why it fits `/golf`.

### 3) Visual Direction Decision
1. Choose one visual direction before implementation:
   - `Editorial Sportsbook` (bold typography, warm neutrals, card-like modules)
   - `Quant Terminal` (tight grid, restrained palette, high-contrast numerics)
   - `Modern Broadcast` (clean panels, richer event context, color-coded status)
2. Define final design tokens:
   - typography scale and families
   - spacing scale
   - border radius and shadow levels
   - semantic color roles (background/surface/text/accent/success/danger/muted)
3. Document token table and usage rules here before coding.

### 4) UX Structure Updates
1. Rework top section to prioritize:
   - event name/date/selection mode
   - model + market quick context
2. Improve controls grouping:
   - model/event/market in one cluster
   - slider controls in another cluster with clearer headers
3. Improve board density:
   - stronger header contrast and sort state clarity
   - consistent numeric alignment and column padding
   - optional sticky first column for player name (if usability improves)

### 5) Implementation Sequence
1. Tokenize styles in `frontend/src/styles/global.css` (or split into component-level style files if needed).
2. Update markup in `frontend/src/pages/golf.astro` only where needed to support improved hierarchy and states.
3. Keep existing behavior contracts intact:
   - search/sort/slider/event/market/model interactions unchanged.
4. Add targeted visual-state hooks (CSS classes/data attributes) to support:
   - loading
   - empty
   - error
   - sorted column emphasis

### 6) Validation and QA
1. Functional guardrail:
   - rerun existing frontend tests and build.
2. Visual QA checklist:
   - desktop (>=1280px)
   - tablet (~768-1024px)
   - mobile (~390px width)
3. Accessibility checks:
   - keyboard focus visibility
   - color contrast for text + data states
   - readable tap targets for sort/search controls
4. Performance checks:
   - avoid expensive layout thrash in large tables
   - no heavy assets/fonts that degrade first paint.

## Deliverables
1. Approved visual direction and token table.
2. Updated `/golf` UI styles and markup polish.
3. Screenshot set (before/after desktop + mobile).
4. Short QA report confirming:
   - no functional regressions
   - visual acceptance criteria met.

## Acceptance Criteria
1. UI quality is materially improved in hierarchy, readability, and polish.
2. Existing Issue #1 behavior remains intact.
3. Mobile and desktop both pass visual and usability review.
4. Final sign-off is based on full-stack runtime validation plus human visual review.
