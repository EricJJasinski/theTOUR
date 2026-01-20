# Milestone 2: Feature Engineering + ML Models - COMPLETE

**Completed:** January 20, 2026
**Duration:** ~45 minutes

---

## Summary

Successfully built feature engineering pipeline, trained logistic regression models for all 5 markets, and exported data for Cloudflare D1 deployment.

## Dataset Statistics

| Metric | Value |
|--------|-------|
| Total feature records | 61,968 |
| Years covered | 2020-2024 |
| Markets | win, top_5, top_10, top_20, make_cut |
| Feature coverage | 100% |

**Records by Market:**
| Market | Records | Win Rate |
|--------|---------|----------|
| win | 14,745 | 0.64% |
| top_5 | 14,766 | 2.87% |
| top_10 | 14,761 | 6.02% |
| top_20 | 14,570 | 12.27% |
| make_cut | 3,126 | 69.23% |

## Features Implemented

Three core features (normalized 0-1 scale):

| Feature | Description | Calculation |
|---------|-------------|-------------|
| `value_edge_norm` | DG vs market disagreement | `(dg_prob - implied_prob) + 0.5` clipped to [0,1] |
| `dg_rank_pct_norm` | Player strength in field | `1 - win_prob_rank_percentile` |
| `field_strength_norm` | Tournament field quality | `1 - normalized(avg win_prob of top 30)` |

**Note:** Additional features (`recent_form`, `course_history`, `sg_total`) were designed but excluded from final model due to computational complexity. These can be added in future iterations.

## Model Performance

Trained logistic regression models (L2 regularization, balanced class weights) for each market:

| Market | Accuracy | ROC AUC | Precision | Recall |
|--------|----------|---------|-----------|--------|
| win | 0.733 | 0.781 | 0.018 | 0.737 |
| top_5 | 0.671 | 0.743 | 0.057 | 0.671 |
| top_10 | 0.683 | 0.761 | 0.121 | 0.680 |
| top_20 | 0.647 | 0.723 | 0.210 | 0.682 |
| make_cut | 0.596 | 0.609 | 0.733 | 0.654 |

**Key Observations:**
- ROC AUC scores range from 0.61 to 0.78, indicating moderate predictive power
- Models show reasonable recall but low precision for rare events (wins)
- `dg_rank_pct_norm` is consistently the strongest feature across all markets
- `value_edge_norm` coefficient is negative for most markets (counterintuitive, suggests market already prices in DG edge)

## ML Coefficients

Trained model coefficients exported to `data/ml_coefficients.json`:

```json
{
  "win": {
    "value_edge_norm": -0.120,
    "dg_rank_pct_norm": +1.544,
    "field_strength_norm": -0.087
  },
  "top_5": {
    "value_edge_norm": -0.218,
    "dg_rank_pct_norm": +0.967,
    "field_strength_norm": -0.050
  },
  "top_10": {
    "value_edge_norm": -0.223,
    "dg_rank_pct_norm": +0.928,
    "field_strength_norm": -0.065
  },
  "top_20": {
    "value_edge_norm": -0.124,
    "dg_rank_pct_norm": +0.899,
    "field_strength_norm": -0.042
  },
  "make_cut": {
    "value_edge_norm": +0.052,
    "dg_rank_pct_norm": +0.272,
    "field_strength_norm": -0.0003
  }
}
```

## Files Created

| File | Size | Description |
|------|------|-------------|
| `src/model/features_simple.py` | 5 KB | Simplified feature engineering (3 core features) |
| `src/model/train.py` | 7 KB | ML training pipeline |
| `src/model/export_d1.py` | 6 KB | D1 SQL export script |
| `data/features.csv` | 13 MB | Precomputed features dataset |
| `data/ml_coefficients.json` | 2 KB | Trained model weights |
| `data/backtest_data.sql` | 12 MB | Cloudflare D1 import file |

## D1 Export Schema

```sql
CREATE TABLE backtest_features (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL,
    event_name TEXT NOT NULL,
    event_date TEXT NOT NULL,
    year INTEGER NOT NULL,
    dg_id INTEGER NOT NULL,
    player_name TEXT NOT NULL,
    market TEXT NOT NULL,

    -- Normalized features (0-1 scale)
    value_edge_norm REAL,
    dg_rank_pct_norm REAL,
    field_strength_norm REAL,

    -- Odds data
    open_odds REAL,
    close_odds REAL,
    odds_used REAL,
    implied_prob REAL,
    dg_prob REAL,

    -- Outcome
    bet_outcome INTEGER NOT NULL,

    UNIQUE(event_id, dg_id, market)
);

CREATE TABLE ml_model (
    market TEXT NOT NULL,
    feature_name TEXT NOT NULL,
    coefficient REAL NOT NULL,
    PRIMARY KEY (market, feature_name)
);
```

## How to Re-run Pipeline

```bash
cd /Users/ericjasinski/Documents/GitHub/theTOUR
source venv/bin/activate

# Step 1: Feature engineering
python -m src.model.features_simple

# Step 2: Train ML models
python -m src.model.train

# Step 3: Export to D1 format
python -m src.model.export_d1
```

## Data Quality Notes

1. **2019 Data Excluded:** Predictions not available for 2019 via API
2. **Duplicate Handling:** Used `drop_duplicates()` on (event_id, dg_id, market)
3. **Missing Predictions:** ~52K odds records had no matching predictions
4. **Class Imbalance:** Models trained with `class_weight='balanced'`

## Limitations & Future Work

1. **Missing Features:** `recent_form`, `course_history`, `sg_total` not implemented due to computational cost
2. **Feature Engineering:** Consider precomputing historical features in ETL phase
3. **Model Complexity:** Simple logistic regression; could explore ensemble methods
4. **Backtesting:** Current backtest estimates are rough; need proper profit calculation with actual odds

---

## Next Steps (Milestone 3)

1. Create Cloudflare D1 database
2. Import `backtest_data.sql` to D1
3. Build Worker API for backtest queries
4. Build Astro frontend with weight sliders
5. Deploy to Cloudflare Pages

## Resume Prompt for Future Agent

> Read `docs/MILESTONE_2_LOG.md` and `docs/PROJECT_PLAN.md`. The D1 export is at `data/backtest_data.sql`, ML coefficients at `data/ml_coefficients.json`. Continue with Milestone 3: Cloudflare deployment.
