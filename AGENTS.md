This repo has a scratchpad.md which you should always read, in addition to README.md before getting started on any request for context.

As you go through any update or change to this repo, changes to overall project architechture or requirements should be made in README.md

Summaries of changes should be recorded as a recored in a Changelog rectino of scatchpad.md.  Scratchpad.md also has an overall to do list for the repo which you should note if a recently completed task has altered.  Not all tasks will be directly reated to the overall todo list. 
# AGENTS

## Purpose
Keep this file evergreen and lightweight. Put session-specific notes in `scratchpad.md`, not here.

## Repo Conventions
- Use `scratchpad.md` for TODOs, learnings, and handoff context.
- Run data integrity checks before rebuilding weekly board artifacts:
  - `python -m src.model.validate_integrity`
- Weekly board build/export flow:
  - `python -m src.model.build_weekly_board`
  - `python -m src.model.export_weekly_d1`
- Live board data refresh flow:
  - `python -m src.etl.refresh_live_board_data`

## Product Rules (Current)
- Golf UI route is `/golf`.
- Weekly tournament selection priority:
  1. active
  2. next upcoming
  3. latest current-season available
  4. historical fallback
- Slider behavior is post-model adjustment (no live model retraining).

Don't run smoke tests unless they are likely to be impacted by the changes made.