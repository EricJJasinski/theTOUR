# Workers Setup

This repo uses a single Wrangler config at:
- `workers/wrangler.toml`

D1 is referenced by **binding name** `DB`.

## First-time setup

1. Log in:
```bash
npx wrangler login
```

2. Create (or choose) your D1 database:
```bash
cd workers
npm install
npm run d1:list
# optional: npx wrangler d1 create golf-betting
```

3. Ensure `workers/wrangler.toml` has the correct database id:
```toml
[[d1_databases]]
binding = "DB"
database_name = "golf-betting"
database_id = "<your-real-d1-uuid>"
```

## Import SQL

From `workers/`:

```bash
npm run d1:import:backtest
npm run d1:import:weekly
```

## Run locally

```bash
npm run dev
```

`npm run dev` uses `wrangler dev --remote` so the API reads your remote D1 data.
If you explicitly want local D1 dev, use:

```bash
npm run d1:import:weekly:local
npm run dev:local
```

## Deploy

```bash
npm run deploy
```

## Common error

`Couldn't find a D1 DB with the name or binding ...`

Means one of:
- you ran wrangler from the wrong directory (must use `workers/wrangler.toml`), or
- `database_id` in `workers/wrangler.toml` is still placeholder/wrong, or
- binding name mismatch (`DB` is required in this repo).
