# OneStop Auction — independent security audit handoff

## Source snapshot

- Public repository: https://github.com/yarulinnikita777-maker/OneStop
- Branch: `main`
- Imported snapshot commit: `017c0e7b40bf11cdb034e9c99be434054a968124`
- Source repository at snapshot time: `yarulinnikita777-maker/OneStop-auction`
- Source branch: `main`
- Source commit: `bbdca5c14cb97213fda347cc4b0caa1bf07ffcb0`
- Snapshot contains 56 tracked text/source files across backend, bot, Mini App, contracts, tests, CI and documentation.

This is a source snapshot, not a Git history mirror. The source files were copied into the public repository's main branch. No production `.env` file or database dump was copied.

## Repository layout

- `backend/app/main.py` — FastAPI application, SQLAlchemy models, auction/deal/admin endpoints, Telegram webhook, premium-placement payment verification and payment configuration endpoints.
- `backend/app/ton_escrow_verifier.py` — pure TON trace / recipient-side Jetton settlement verification helpers.
- `backend/app/escrow_registry.py` — validation for testnet escrow metadata registration.
- `backend/tests/` — Python regression tests.
- `bot/` — Telegram bot.
- `miniapp/` — React + TypeScript + Vite Mini App.
- `contracts/` — Acton/Tolk escrow prototype, storage, deployment and multisig scripts, contract tests.
- `docs/` — security, escrow design, release gates, arbitration and deployment documentation.
- `.github/workflows/` — Mini App/backend CI and TON escrow contract CI.
- `.env.example` — variable names and placeholders only.

## Database schema and migrations

SQLAlchemy declarative models are currently defined in `backend/app/main.py`. The current tables include:

- `auctions`
- `placement_payments`
- `bids`
- `auction_deals`
- `deal_messages`
- `deal_reviews`
- `deal_events`
- `deal_evidence`
- `finance_ledger`
- `deal_escrows`
- `auction_reports`
- `product_images`

Important limitation: this snapshot does **not** contain Alembic or a dedicated migrations directory / versioned migration history. Startup uses SQLAlchemy `create_all` plus a small compatibility ALTER for `placement_payments.payer_jetton_wallet`. Treat schema evolution as a finding; do not assume a reproducible migration chain exists.

## TON and payment architecture — exact boundary

### Existing premium-listing payment (separate from deal escrow)

The existing application has a fixed 25 USDT premium-listing placement payment. The buyer sends a Jetton transfer directly to the configured merchant/treasury Jetton wallet. The API checks TONAPI Jetton transfer history, payer wallet, amount, destination, comment/invoice and time window before publishing the listing. This is a direct merchant payment, not escrow, and it is not a buyer-to-seller auction settlement.

The repository contains variable names/placeholders only; no treasury private key, wallet seed, API token or production `.env` is included. The original README records that this placement path was enabled in production. The auditor should treat it as a separate existing mainnet payment path and verify the current deployment/config independently. Do not mistake it for deal escrow.

### Buyer-to-seller escrow

- `GET /api/payments/config` reports escrow checkout disabled / `integration_pending`.
- `GET /api/deals/{deal_id}/payment` reports secure escrow checkout is not live and warns users not to transfer funds outside OneStop.
- `POST /api/admin/deals/{deal_id}/escrow/register` registers admin-supplied testnet escrow metadata only. The record is `unverified`; registration does not prove deployment, wallet derivation, on-chain getter state or funding.
- `TON_ESCROW_TESTNET_USDT_MASTER_ADDRESS` is a placeholder in `.env.example`; no testnet master value is supplied.
- `backend/app/ton_escrow_verifier.py` validates a finalized successful TON trace and an exact recipient-side Jetton transfer (master, sender, recipient, amount and query_id). It is currently a pure helper and is not wired into a production deal settlement worker / lifecycle.
- There is no production escrow funding indexer/webhook or end-to-end reconciliation worker in this snapshot.
- There is no production backend signer/transfer dispatcher for buyer-to-seller release/refund. The contract prototype can initiate TEP-74 payout/refund requests, but that is not a deployed, production-operated payout service.
- The deployment script derives the escrow Jetton wallet by calling the configured Jetton master's `get_wallet_address(escrow_address)`. Backend-side independent derivation and comparison against deployed contract getter state are not yet integrated.
- Contract and resolver deployment scripts are testnet-oriented. No deployed escrow or resolver address is supplied.

### Contract prototype

`contracts/contracts/OneStopEscrow.tolk` is a settlement-initiation prototype. It includes TEP-74 transfer notification handling, expected Jetton-wallet sender validation, exact amount/buyer/query_id checks, one-time funding, funding expiry and `EXPIRED_FUNDED` late-deposit refund state, dispute freeze, buyer receipt-triggered seller payout initiation, mutual cancellation/refund initiation, 2-of-3 resolver decision handling, and recovery of an initial bounced Jetton-wallet request.

The contract does not independently prove recipient-side settlement after an outgoing Jetton transfer. The backend must independently verify downstream transaction outcomes before any terminal payout/refund state is shown. The prototype is not deployed, not testnet-accepted as a complete end-to-end system, and not independently audited. Do not deploy it or use it to receive funds.

## Admin, disputes and recovery

- Admin access is based on the `ADMIN_TELEGRAM_IDS` allowlist.
- Deal evidence is stored and access is restricted to deal participants and allowlisted admins.
- Admin dispute queue, evidence access, moderation actions and finance ledger exist.
- Manual admin dispute resolution is guarded for funded deals.
- Escrow registry endpoints are admin-only and testnet-only.
- Contract resolver prototype uses a 2-of-3 Multisig V2.1 flow; deployment scripts and integration test are included. Production signer custody, resolver configuration verification and full testnet acceptance remain outstanding.

## Dependencies and reproducibility

- Python dependency manifests: `backend/requirements.txt`, `bot/requirements.txt` (pinned direct versions).
- Frontend manifest: `miniapp/package.json`.
- No npm lockfile is present in the source snapshot.
- No separate Python lockfile is present.
- Contract CI pins upstream `acton-contracts` to commit `d721c3179696b453a9490fcfd2f30770f8c234b4`; Acton toolchain version used for the upstream multisig regression suite is 1.2.0.
- Dockerfiles, `docker-compose.yml`, `render.yaml`, `backend/vercel.json` and GitHub Actions workflows are included.

## Verified CI evidence from the source repository

GitHub Actions run on source commit `bbdca5c14cb97213fda347cc4b0caa1bf07ffcb0`:

- Run: https://github.com/yarulinnikita777-maker/OneStop-auction/actions/runs/48874049339
- Mini App: dependency installation and `npm run build` (TypeScript check + Vite production build) — success.
- Backend: dependency installation, `python -m compileall -q app`, and `python -m unittest discover -s tests -v` — success.
- Exact backend test log: `Ran 53 tests in 0.006s`; `OK`.
- Both workflow jobs completed with conclusion `success`.

This CI run verifies the source repository snapshot before transfer. It does not establish a full on-chain Testnet escrow lifecycle or prove that the contract is safe for real funds.

## Known audit priorities / limitations

1. Integrate the finalized trace verifier into a durable deal lifecycle/reconciliation worker with idempotency, retries, replay protection and atomic state transitions.
2. Independently derive the Jetton wallet from the allowlisted master and verify deployed escrow getter/code/state before accepting registration as verified.
3. Implement and test complete Testnet buyer funding → escrow credit → receipt confirmation → seller payout, plus buyer refund, late funding, disputes, bounced requests and downstream failed transfers.
4. Add recipient-side verification for outgoing Jetton transfers; a queued outgoing message is not proof of recipient credit.
5. Verify 2-of-3 resolver deployment, exact signer set/threshold and operational recovery procedures on Testnet.
6. Add Alembic or another versioned migration system and a reproducible migration history.
7. Add lockfiles / reproducible dependency resolution.
8. Review premium-placement mainnet flow separately from escrow; verify the live treasury and TONAPI configuration in deployment without exposing secrets.
9. Complete KYC/AML, sanctions, jurisdictional and operational review before broad launch.

## Handoff safety rules

- No private keys, seed phrases, API tokens, production `.env` files or personal-data database dumps are part of this snapshot.
- Only use public addresses and isolated Testnet wallets for audit tests.
- Keep buyer/seller escrow payments disabled. Do not enable mainnet escrow or claim automatic buyer/seller payouts.
- The auditor's separately tested 42/42 TEP-74 core is not yet part of this repository snapshot. Integrate it only through a reviewed patch and tests; preserve attribution and test evidence.
- Return findings, a focused patch, tests and a PR targeting `security/escrow-audit-hardening` from the then-current `main`.
