# Milestone 2B: Advanced Features + Ensemble Model

**Status:** IN PROGRESS  
**Prerequisite:** Milestone 2A (Complete)  
**Last Updated:** January 22, 2026

**Bug Fix Applied:** The original `features_advanced.py` had a bug where `start_date` was empty in `features_alpha.csv`, causing all date comparisons to fail. This has been fixed by merging `start_date` from the tournaments table.

---

## Executive Summary

Milestone 2A successfully identified that `make_cut` market is profitable (+10.8% ROI) but win/top_5/top_10 markets are not. This milestone builds golf-specific features (course fit, peak performance, closing ability) and tests ensemble methods (XGBoost) to improve prediction on non-make_cut markets.

---

## 1. Problem Statement

### Current State (Milestone 2A)

| Market | Avg OOS ROI | Status |
|--------|-------------|--------|
| make_cut | **+10.8%** | ✅ Profitable |
| win | -8.1% | ❌ Losing money |
| top_5 | -7.3% | ❌ Losing money |
| top_10 | -10.6% | ❌ Losing money |
| top_20 | -6.3% | ❌ Losing money |

### Why make_cut Works But Wins Don't

**make_cut prediction:**
- High base rate (~80%) → easier to predict
- Form-driven → recent SG highly predictive
- Less variance → one bad round doesn't kill you

**Tournament wins:**
- Low base rate (<1%) → extreme class imbalance
- High variance → hot putter on Sunday changes everything
- Requires peak performance, not just average
- Course-specific → Augusta vs Pebble Beach need different skills

### Hypothesis

Current features (`sg_total_5`, `sg_trend`) capture **average form** but miss:
1. **Peak capability** - wins require best rounds, not average
2. **Course fit** - player strengths must match course demands
3. **Closing ability** - some players perform under pressure, others fold
4. **Non-linear interactions** - "long hitter + long course" matters

---

## 2. New Features to Build

**File:** `src/model/features_advanced.py`

### Feature Specifications

| Feature | Description | Golf Logic | Calculation |
|---------|-------------|------------|-------------|
| `sg_peak_5` | Maximum SG in last 5 events | Wins require peak performance, not average | `MAX(sg_total) WHERE last 5 events` |
| `sg_volatility` | StdDev of last 10 SG | Streaky players may be undervalued for wins | `STDDEV(sg_total) WHERE last 10 events` |
| `course_fit_score` | Player SG profile × course demands | Augusta vs Pebble Beach need different skills | See section 2.1 |
| `sg_weighted_recent` | Exponential decay weighting | Recent form matters more than older | `0.4*sg_1 + 0.3*sg_2 + 0.2*sg_3 + 0.1*sg_4` |
| `course_history_sg` | Average SG at this specific course | Past course performance predicts future | `AVG(sg_total) WHERE course = current` |
| `closing_ability` | Final round SG when in top-20 | Closers vs chokers | `AVG(final_round_SG) WHERE finish <= 20` |

### 2.1 Course Fit Score (Detailed)

**Concept:** Match player strengths to course demands.

**Step 1:** Characterize each course by what SG categories correlate with wins:
```sql
-- For each course, what SG categories matter most?
course_demands = {
    'sg_ott_weight': correlation(sg_ott, finish) at this course,
    'sg_app_weight': correlation(sg_app, finish) at this course,
    'sg_putt_weight': correlation(sg_putt, finish) at this course
}
```

**Step 2:** Match player's SG profile:
```python
player_profile = [player_avg_sg_ott, player_avg_sg_app, player_avg_sg_putt]
course_demands = [course_ott_weight, course_app_weight, course_putt_weight]
course_fit_score = dot_product(player_profile, course_demands)
```

**Example:**
- Augusta: Heavy emphasis on approach shots (sg_app_weight = 0.6)
- Player A: Elite approach player (sg_app = +1.5)
- → High course_fit_score

### 2.2 Closing Ability (Detailed)

**Concept:** Some players perform better when in contention.

**Calculation:**
```sql
-- For each player, get final round SG when they were in top-20 after 54 holes
closing_ability = AVG(final_round_sg_total) 
    WHERE finish_position <= 20 
    AND rounds_played = 4
```

**Why it matters:** Players who shoot well on Sunday when in contention are more likely to win.

---

## 3. Implementation Plan

### Step 3.1: Build Advanced Features

**File:** `src/model/features_advanced.py`

- Load `features_alpha.csv` as base
- Compute 6 new features using SQL window functions (for performance)
- Merge with alpha features
- Save to `data/features_advanced.csv`

**Dependencies:**
- `data/golf_betting.db` (has round-by-round SG data)
- `data/features_alpha.csv` (from Milestone 2A)

### Step 3.2: Logistic Regression Comparison

**File:** `src/model/train_advanced_lr.py`

- Load `features_advanced.csv`
- Train logistic regression with ALL features (alpha + advanced)
- Walk-forward validation (same 4 folds as 2A)
- Save results to `data/advanced_lr_results.json`
- Compare to baseline (`data/alpha_model_results.json`)

**Purpose:** Isolate whether new features help, independent of model choice.

### Step 3.3: XGBoost Ensemble Model

**File:** `src/model/train_xgboost.py`

**Why XGBoost:**
- Captures non-linear feature interactions automatically
- Handles class imbalance better (`scale_pos_weight`)
- Feature importance tells us what matters
- State-of-the-art for tabular data

**Configuration:**
```python
import xgboost as xgb

params = {
    'objective': 'binary:logistic',
    'scale_pos_weight': n_negative / n_positive,  # Handle class imbalance
    'max_depth': 5,
    'learning_rate': 0.1,
    'n_estimators': 100,
    'eval_metric': 'auc',
    'random_state': 42
}
```

- Walk-forward validation (same 4 folds)
- Save results to `data/xgboost_results.json`
- Export feature importance to `data/xgboost_feature_importance.json`

---

## 4. File Structure

```
src/model/
├── features_alpha.py        # Milestone 2A features (existing)
├── features_advanced.py     # Milestone 2B new features (NEW)
├── train_alpha.py           # Milestone 2A training (existing)
├── train_advanced_lr.py     # LR with advanced features (NEW)
└── train_xgboost.py         # XGBoost ensemble (NEW)

data/
├── features_alpha.csv       # Milestone 2A features (existing)
├── features_advanced.csv    # All features combined (NEW)
├── alpha_model_results.json # Milestone 2A results (existing)
├── advanced_lr_results.json # LR with advanced features (NEW)
└── xgboost_results.json     # XGBoost results + feature importance (NEW)
```

---

## 5. Expected Results Comparison

| Model | Features | win ROI | top_5 ROI | top_10 ROI | make_cut ROI |
|-------|----------|---------|-----------|------------|--------------|
| Baseline LR | Alpha | -8.1% | -7.3% | -10.6% | +10.8% |
| Advanced LR | Alpha + Advanced | ? | ? | ? | ? |
| XGBoost | Alpha + Advanced | ? | ? | ? | ? |

**Success Criteria:**
- At least one non-make_cut market shows improved ROI
- XGBoost outperforms logistic regression (expected due to non-linear interactions)
- Feature importance reveals which advanced features matter most

---

## 6. Task Breakdown

| # | Task | Status | Notes |
|---|------|--------|-------|
| 2B.1 | Create `features_advanced.py` | ✅ Complete | 6 golf-specific features (fixed date bug) |
| 2B.2 | Create `train_advanced_lr.py` | ✅ Complete | LR comparison script ready |
| 2B.3 | Add XGBoost to requirements.txt | ✅ Complete | Added and installed |
| 2B.4 | Create `train_xgboost.py` | ✅ Complete | Ensemble model script ready |
| 2B.5 | Run all models, compare results | ⏳ Pending | Need to re-run features script |
| 2B.6 | Update MILESTONE_2B_LOG.md | ⏳ Pending | Will update after models complete |

---

## How to Run Milestone 2B

### Step 1: Re-run Advanced Features Script

The `features_advanced.csv` file needs to be regenerated after the bug fix.

```bash
cd /Users/ericjasinski/Documents/GitHub/theTOUR
source venv/bin/activate

# Delete the old (broken) file
rm data/features_advanced.csv

# Run the corrected script (takes 15-30 minutes)
python -m src.model.features_advanced
```

**Expected output:** ~70-80% coverage for most advanced features (some records won't have enough history).

### Step 2: Run Logistic Regression Comparison

```bash
python -m src.model.train_advanced_lr
```

**Output:** `data/advanced_lr_results.json`

### Step 3: Run XGBoost Ensemble

```bash
python -m src.model.train_xgboost
```

**Output:** 
- `data/xgboost_results.json`
- `data/xgboost_feature_importance.json`

### Step 4: Compare Results

Compare the three models:
1. **Baseline LR** (from 2A): `data/alpha_model_results.json`
2. **Advanced LR**: `data/advanced_lr_results.json`
3. **XGBoost**: `data/xgboost_results.json`

Update this document with the comparison table.

---

## 7. Success Criteria

Milestone 2B is successful if:

1. ✅ At least 4 new features are computed correctly
2. ✅ XGBoost is trained and evaluated with walk-forward validation
3. ✅ Results comparison is documented
4. ✅ At least one non-make_cut market shows improved ROI (stretch goal)

---

## 8. Resume Prompt for Future Agent

```
Read docs/MILESTONE_2B_LOG.md for the advanced features plan.

Goal: Improve prediction on win/top_5/top_10 markets (currently losing money).

CURRENT STATE: All code files are created and ready. Need to execute the pipeline.

Files ready to run:
- src/model/features_advanced.py - 6 golf-specific features (FIXED: date bug corrected)
- src/model/train_advanced_lr.py - logistic regression with all features
- src/model/train_xgboost.py - XGBoost ensemble model

NEXT STEPS:
1. Delete data/features_advanced.csv (old broken version)
2. Run: python -m src.model.features_advanced (15-30 min)
3. Run: python -m src.model.train_advanced_lr
4. Run: python -m src.model.train_xgboost
5. Compare results and update MILESTONE_2B_LOG.md with comparison table

Expected outputs:
- data/features_advanced.csv (with populated advanced features)
- data/advanced_lr_results.json
- data/xgboost_results.json
- data/xgboost_feature_importance.json

Reference: data/alpha_model_results.json contains baseline (Milestone 2A) results.
```

---

## Appendix: Reference Files

| File | Purpose |
|------|---------|
| `docs/MILESTONE_2A_LOG.md` | Baseline results and methodology |
| `src/model/features_alpha.py` | Existing feature engineering |
| `src/model/train_alpha.py` | Walk-forward training template |
| `data/features_alpha.csv` | Base features dataset |
| `data/alpha_model_results.json` | Baseline model results |

---

*Document created: January 21, 2026*  
*Status: PLANNED — Awaiting implementation*
