# Milestone 2A: Feature Reassessment - Alpha-Generating Features

**Status:** PLANNED  
**Prerequisite:** Milestone 2 (Complete)  
**Blocking:** Milestone 3 (Cloudflare Deployment)

---

## Executive Summary

Milestone 2 successfully trained logistic regression models, but analysis reveals a fundamental flaw: the dominant feature (`dg_rank_pct_norm`) is derived from DataGolf's own predictions, creating a circular dependency with no betting edge. This document outlines a plan to build features from **actual player statistics** that may contain alpha not yet priced into betting markets.

---

## 1. Issue Analysis

### The Circular Dependency Problem

The current model's strongest feature is `dg_rank_pct_norm`, which is calculated as:

```python
df['dg_rank_pct'] = df.groupby('event_id')['win_prob'].rank(ascending=False, pct=True)
df['dg_rank_pct_norm'] = 1 - df['dg_rank_pct']
```

**The problem:** `win_prob` is DataGolf's pre-tournament prediction. Using it to predict outcomes is essentially asking "do DataGolf favorites win more often?" — the answer is obviously yes, but this provides **zero betting edge** because:

1. Sportsbooks already incorporate DataGolf-style models into their odds
2. The market has already priced in "player strength"
3. We're not finding information the market doesn't have

### Evidence from Model Coefficients

From `data/ml_coefficients.json`:

```json
{
  "win": {
    "value_edge_norm": -0.120,
    "dg_rank_pct_norm": +1.544,   // <-- Dominates by 12x
    "field_strength_norm": -0.087
  }
}
```

**Key observations:**
- `dg_rank_pct_norm` coefficient is 12x larger than other features
- `value_edge_norm` is **negative** — when DG disagrees with the market, the market is often right
- This suggests the market already efficiently prices DataGolf's edge

### Why Current Features Lack Alpha

| Feature | Issue |
|---------|-------|
| `dg_rank_pct_norm` | Derived from DG's `win_prob` — circular, no edge |
| `value_edge_norm` | Negative coefficient — market already prices DG edge |
| `field_strength_norm` | Derived from DG's `win_prob` — same problem |

**Conclusion:** All three features ultimately derive from DataGolf predictions, which the market already incorporates.

---

## 2. Training Data and Backtest Validity

Understanding the relationship between training methodology and backtest reliability is critical for assessing whether model results translate to real betting profits.

### Current Training Approach

The Milestone 2 model was trained on:
- **Data:** 2020-2024 (all years combined)
- **Split:** Random 80/20 train/test
- **Features:** 3 normalized features (all derived from DG predictions)

**Problems with this approach:**
1. Random split allows future data to leak into training
2. Model may learn year-specific patterns that don't generalize
3. Backtest on in-sample years overstates performance

### Data Leakage Risks

| Risk Type | Current Status | Mitigation |
|-----------|---------------|------------|
| Future data in features | LOW (features use pre-tournament data) | Verify rolling calculations |
| Future data in training | HIGH (random split) | Use temporal split |
| Same-event data in features | NONE (only pre-event predictions used) | Maintain discipline |
| Lookahead in rolling stats | POTENTIAL (if implemented incorrectly) | Strict date filtering |

### Recommended Train/Test Strategy

**Primary: Temporal Split**
```
Train: 2020, 2021, 2022, 2023  (~49,000 records)
Test:  2024                    (~13,000 records)
```

**Why temporal split:**
- Simulates real betting: you can only train on past data
- 2024 is true out-of-sample — model never saw it during training
- Reveals if patterns persist or were overfitted

**Alternative: Walk-Forward Validation**
```
Fold 1: Train 2020-2021, Test 2022
Fold 2: Train 2020-2022, Test 2023
Fold 3: Train 2020-2023, Test 2024
```
- Higher confidence in model stability
- More complex to implement
- Consider for future iteration

### What Makes Backtest Results Meaningful

| Training Approach | Backtest Validity | Risk Level |
|-------------------|-------------------|------------|
| Random train/test split | Low | Future data leaks into training |
| Temporal split (2020-23 / 2024) | Medium | Single test year has variance |
| Walk-forward (yearly folds) | High | Requires more complex training logic |
| Feature uses future data | Invalid | Lookahead bias destroys all results |

### Feature Hygiene Checklist

Before implementing any new feature, verify:

- [ ] Rolling stats use ONLY events with `start_date < current_event_date`
- [ ] No same-event results used (SG from current tournament)
- [ ] Strokes gained comes from `results` table with proper date filtering
- [ ] Course history excludes current event
- [ ] Market odds use `open_odds` (not close, which may have late information)

### Connection to Backtesting UI (Milestone 3)

The frontend should clearly communicate data validity:

1. **Display training years** — "Model trained on 2020-2023"
2. **Highlight out-of-sample results** — "2024 ROI (out-of-sample): +X%"
3. **Add UI controls** — Let user select train/test cutoff year
4. **Show both metrics** — In-sample vs out-of-sample performance
5. **Add `is_training_data` column** — So UI can filter/highlight appropriately

---

## 3. Available Data Inventory

The database contains rich player statistics that are **not currently used** in the model.

### Results Table Schema

From `src/etl/build_database.py`:

```sql
CREATE TABLE results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER,
    year INTEGER,
    dg_id INTEGER,
    player_name TEXT,
    finish_position TEXT,
    finish_numeric INTEGER,
    total_strokes INTEGER,
    rounds_played INTEGER,
    sg_total REAL,      -- Strokes Gained: Total
    sg_ott REAL,        -- Strokes Gained: Off-the-Tee (driving)
    sg_app REAL,        -- Strokes Gained: Approach
    sg_arg REAL,        -- Strokes Gained: Around-the-Green
    sg_putt REAL,       -- Strokes Gained: Putting
    UNIQUE(event_id, year, dg_id)
);
```

### Data Coverage

| Table | Records | Notes |
|-------|---------|-------|
| `results` | 33,937 | Tournament results with SG breakdown |
| `tournaments` | 267 | PGA Tour events 2019-2024 |
| `dg_predictions` | 28,486 | Pre-tournament predictions (2020+) |
| `market_odds` | 122,964 | DraftKings odds (5 markets) |

### Strokes Gained Categories

| Column | Description | Potential Signal |
|--------|-------------|------------------|
| `sg_total` | Overall strokes gained | General skill level |
| `sg_ott` | Off-the-tee (driving) | Advantage on long courses |
| `sg_app` | Approach shots | Precision, course fit |
| `sg_arg` | Around-the-green | Short game, recovery |
| `sg_putt` | Putting | Hot/cold streaks, green type fit |

---

## 4. Proposed Alpha Features

These features use actual player performance data and may capture signals not fully priced by the market.

### Feature Specifications

| Feature | Description | Calculation | Alpha Hypothesis |
|---------|-------------|-------------|------------------|
| `sg_rolling_5` | Average total SG over last 5 events | `AVG(sg_total) WHERE event_date < current` | Recent form baseline |
| `sg_trend_5` | SG improvement trajectory | `sg_last_2 - sg_prev_3` | Improving players undervalued |
| `sg_putt_hot` | Putting vs 10-event average | `sg_putt_last_2 - sg_putt_avg_10` | Putting streaks unpredictable |
| `sg_ott_fit` | Driving SG on courses >7200 yards | Course-specific `sg_ott` average | Course fit underweighted |
| `sg_consistency` | StdDev of finishes (lower = consistent) | `STDDEV(finish_numeric)` | Low variance undervalued |
| `comeback_signal` | Good SG despite missed cut | `sg_total > 0 AND finish = 'CUT'` | Unlucky results revert |

### Feature Prioritization

**Phase 1 (Implement First):**
1. `sg_rolling_5` — Simple, direct use of existing data
2. `sg_trend_5` — Tests form momentum hypothesis
3. `sg_putt_hot` — Putting streaks are a known phenomenon

**Phase 2 (If Phase 1 shows promise):**
4. `sg_ott_fit` — Requires course metadata (length)
5. `sg_consistency` — Variance-based feature
6. `comeback_signal` — Binary flag

### Example Calculation: sg_rolling_5

```sql
-- For each player-event, get avg SG from previous 5 events
WITH player_history AS (
    SELECT 
        r.dg_id,
        r.event_id,
        t.start_date,
        r.sg_total,
        ROW_NUMBER() OVER (
            PARTITION BY r.dg_id 
            ORDER BY t.start_date
        ) as event_order
    FROM results r
    JOIN tournaments t ON r.event_id = t.event_id
)
SELECT 
    current.dg_id,
    current.event_id,
    AVG(history.sg_total) as sg_rolling_5
FROM player_history current
LEFT JOIN player_history history 
    ON history.dg_id = current.dg_id
    AND history.start_date < current.start_date
    AND history.event_order >= current.event_order - 5
    AND history.event_order < current.event_order
GROUP BY current.dg_id, current.event_id;
```

---

## 5. Technical Implementation Plan

### Step 5a: Pre-compute Rolling Features in ETL

Create a new table for efficient feature lookup:

```sql
CREATE TABLE player_rolling_stats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dg_id INTEGER NOT NULL,
    event_id INTEGER NOT NULL,
    event_date TEXT NOT NULL,
    
    -- Rolling averages (last 5 events)
    sg_total_5 REAL,
    sg_ott_5 REAL,
    sg_app_5 REAL,
    sg_arg_5 REAL,
    sg_putt_5 REAL,
    finish_avg_5 REAL,
    
    -- Trend features
    sg_trend REAL,           -- recent vs older
    sg_putt_hot REAL,        -- putting momentum
    
    -- Consistency
    finish_stddev REAL,
    
    -- Metadata
    events_played INTEGER,   -- total prior events
    
    UNIQUE(event_id, dg_id),
    FOREIGN KEY (event_id) REFERENCES tournaments(event_id),
    FOREIGN KEY (dg_id) REFERENCES players(dg_id)
);
```

**Implementation approach:**
- Use SQL window functions for efficiency (not Python loops)
- Build in ETL phase, not per-query
- Strict temporal ordering: only events before `current.start_date`

### Step 5b: Create New Feature Engineering Script

Create `src/model/features_alpha.py`:

```python
"""
Alpha-generating features from player statistics.
Uses rolling strokes gained data, not DG predictions.
"""

def build_alpha_features(conn):
    """
    Build features from actual player stats.
    
    Key differences from features_simple.py:
    1. No use of dg_rank_pct (circular)
    2. Uses sg_* columns from results table
    3. Rolling calculations with strict temporal ordering
    """
    
    # Step 1: Compute rolling stats (pre-event only)
    # Step 2: Join with predictions and odds
    # Step 3: Normalize to 0-1 scale
    # Step 4: Temporal train/test split
    
    pass
```

### Step 5c: Retrain with Proper Splits

Modify `src/model/train.py`:

```python
# OLD (problematic)
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2)

# NEW (temporal split)
train_mask = df['year'] <= 2023
test_mask = df['year'] == 2024

X_train, y_train = X[train_mask], y[train_mask]
X_test, y_test = X[test_mask], y[test_mask]

# Store split info
model_metadata = {
    'train_years': [2020, 2021, 2022, 2023],
    'test_years': [2024],
    'n_train': len(X_train),
    'n_test': len(X_test)
}
```

### Step 5d: Update D1 Export

Add training metadata to `data/backtest_data.sql`:

```sql
-- Add column to track train/test status
ALTER TABLE backtest_features ADD COLUMN is_training_data INTEGER;

-- Populate based on year
UPDATE backtest_features SET is_training_data = 1 WHERE year <= 2023;
UPDATE backtest_features SET is_training_data = 0 WHERE year = 2024;

-- Add model metadata table
CREATE TABLE model_metadata (
    key TEXT PRIMARY KEY,
    value TEXT
);

INSERT INTO model_metadata VALUES ('train_years', '2020,2021,2022,2023');
INSERT INTO model_metadata VALUES ('test_years', '2024');
INSERT INTO model_metadata VALUES ('model_version', '2a');
```

---

## 6. Evaluation Strategy

### Primary Metrics

| Metric | Definition | Target |
|--------|------------|--------|
| **Out-of-sample ROI** | Profit / Amount wagered on 2024 data | > 0% |
| **In-sample ROI** | Profit / Amount wagered on 2020-2023 | Baseline comparison |
| **Overfitting gap** | In-sample ROI - Out-of-sample ROI | < 5% |

### Comparison Framework

Run both models on the same 2024 holdout data:

| Model | 2024 ROI | 2024 Bets | Notes |
|-------|----------|-----------|-------|
| Current (dg_rank_pct) | ? | ? | Baseline |
| Alpha (SG features) | ? | ? | New model |

### Feature Ablation Study

Test each feature's marginal contribution:

```python
# Full model
features_all = ['sg_rolling_5', 'sg_trend_5', 'sg_putt_hot', 'value_edge_norm']
roi_full = backtest(model_all)

# Drop one at a time
for feature in features_all:
    features_minus_one = [f for f in features_all if f != feature]
    model_minus_one = train(features_minus_one)
    roi_minus_one = backtest(model_minus_one)
    
    print(f"Dropping {feature}: ROI change = {roi_full - roi_minus_one}")
```

### Statistical Significance

For a betting model, need ~100+ bets to establish significance:

```python
# Example: Is 10% ROI on 200 bets significant?
from scipy import stats

wins = 20  # 10% win rate on +400 average odds
trials = 200
expected_wins = 200 * 0.08  # ~8% break-even at +400 odds

p_value = 1 - stats.binom.cdf(wins - 1, trials, 0.08)
# If p < 0.05, result is statistically significant
```

---

## 7. Task Breakdown

| # | Task | Est. Time | Dependencies |
|---|------|-----------|--------------|
| 2A.1 | Build `player_rolling_stats` table population script | 45 min | None |
| 2A.2 | Create `src/model/features_alpha.py` with SG features | 30 min | 2A.1 |
| 2A.3 | Implement temporal train/test split in training | 15 min | 2A.2 |
| 2A.4 | Retrain model, compare to baseline | 20 min | 2A.3 |
| 2A.5 | Run feature ablation study | 20 min | 2A.4 |
| 2A.6 | Update D1 export with new features + metadata | 20 min | 2A.4 |
| 2A.7 | Document results in MILESTONE_2A_LOG.md | 15 min | 2A.6 |

**Total estimated time:** ~3 hours

---

## 8. Success Criteria

Milestone 2A is successful if:

1. **New features are implemented** — At least 3 SG-based features computed correctly
2. **Temporal split is used** — Model trained on 2020-2023, tested on 2024
3. **Out-of-sample ROI is reported** — Clear measure of real-world performance
4. **Comparison is documented** — New model vs baseline on same test set
5. **No data leakage** — All features verified to use only pre-event data

**Stretch goals:**
- Out-of-sample ROI > 5%
- Overfitting gap < 3%
- At least one SG feature has significant positive coefficient

---

## 9. Resume Prompt for Future Agent

```
Read docs/MILESTONE_2A_LOG.md for the feature reassessment plan.

Key issue: Current model uses dg_rank_pct_norm (derived from DG's win_prob) 
which has no betting alpha - it just says "bet on favorites."

Your task:
1. Create player_rolling_stats table with SQL window functions
2. Build src/model/features_alpha.py using SG data from results table
3. Implement temporal train/test split (2020-2023 train, 2024 test)
4. Retrain logistic regression WITH new SG features, WITHOUT dg_rank_pct_norm
5. Report out-of-sample 2024 ROI and compare to baseline
6. Update data/backtest_data.sql with new features and is_training_data column

Database: data/golf_betting.db
- results table has sg_total, sg_ott, sg_app, sg_arg, sg_putt (33K records)
- tournaments table has start_date for temporal ordering
- Use features_v2.py as reference for rolling calculation patterns

After completing, update this log with actual results and update status to COMPLETE.
```

---

## Appendix: Reference Files

| File | Purpose |
|------|---------|
| `docs/MILESTONE_1_LOG.md` | Database schema, data coverage |
| `docs/MILESTONE_2_LOG.md` | Current model, coefficients, known issues |
| `src/model/features_v2.py` | Existing (slow) SG feature code |
| `src/model/features_simple.py` | Current production features |
| `src/etl/build_database.py` | Database schema with SG columns |
| `data/golf_betting.db` | Source database |
| `data/ml_coefficients.json` | Current model weights |

---

*Document created: January 20, 2026*  
*Status: PLANNED — Awaiting implementation*
