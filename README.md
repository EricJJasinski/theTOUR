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

# Create D1 and import data
wrangler d1 create golf-betting
wrangler d1 execute golf-betting --file=./data/backtest_data.sql

# Deploy
cd workers && wrangler deploy
cd ../frontend && npm run build && wrangler pages deploy ./dist
```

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
