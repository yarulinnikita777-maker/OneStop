# OneStop Auction

OneStop is a marketplace application with a React/Vite web client, FastAPI backend and PostgreSQL database. Telegram Mini App authentication is currently the account-authentication adapter; Telegram bot polling is optional for local development.

## Run locally

Requirements: Docker Engine and Docker Compose v2.

```sh
cp .env.example .env
docker compose up --build
```

Open:
- Web app: http://localhost:5173
- API documentation: http://localhost:8000/docs
- API health: http://localhost:8000/health

The local stack starts PostgreSQL, API and web client. The web client container listens on port 4173 internally and is exposed on host port 5173. The API waits for PostgreSQL health before starting; the web client waits for API health.

To also run the Telegram bot adapter, set `BOT_TOKEN` and `WEBAPP_URL` in `.env`, then run:

```sh
docker compose --profile telegram up --build
```

## Configuration

Start with `.env.example`. The important settings are:
- `DATABASE_URL`: production PostgreSQL connection string; Docker Compose overrides this for its internal database.
- `CORS_ORIGINS`: comma-separated allowed web origins.
- `BOT_TOKEN`, `BOT_USERNAME`, `WEBHOOK_SECRET`, `WEBHOOK_URL`: Telegram adapter settings.
- `TON_TREASURY_ADDRESS`: public receiving address for the separate 25 USDT premium-listing fee. Leave blank to disable that checkout.
- `TONAPI_TOKEN`: optional TONAPI key for higher request limits.
- `ADMIN_TELEGRAM_IDS`: comma-separated numeric Telegram IDs allowed to access moderation endpoints.
- `TON_ESCROW_TESTNET_USDT_MASTER_ADDRESS`: testnet escrow-verification allowlist; it is separate from the mainnet premium-placement Jetton master.

Never put seed phrases or private keys in environment variables, GitHub, Railway, or Render. Only public wallet addresses belong in configuration.

## Current product scope

- Public auction catalogue, search, category and location filters.
- Auction creation, bids, saved listings, seller profile and deal workflows for authenticated Telegram users.
- Private participant chat, delivery coordination, evidence uploads, reviews, reports and admin moderation.
- TON Connect wallet connection and server-side verification of the separate 25 USDT premium-listing payment.

## Payment boundaries

The 25 USDT premium-listing fee is a direct merchant payment and is not buyer-to-seller escrow. Buyer-to-seller auction checkout, custody, payouts and refunds remain disabled. Do not ask buyers or sellers to transfer purchase funds outside a future verified escrow flow.

The TON escrow contracts are a testnet-oriented prototype. They have not been deployed or independently audited. The release gate is documented in [TON USDT escrow release gate](docs/TON_USDT_ESCROW_RELEASE_GATE.md). KYC/AML, sanctions screening, jurisdiction-specific legal review and operational incident controls are also required before a public real-money launch.

## CI

GitHub Actions builds and type-checks the Mini App, compiles Python modules, runs backend regression tests and validates the Docker Compose configuration. The TON workflow separately runs OneStop contract tests and pinned official TON Jetton/Multisig upstream regression suites.

Source: https://github.com/yarulinnikita777-maker/OneStop
