# Marketplace Readiness Plan

Status: engineering review of the public source snapshot. This document is a work plan, not a security certification and not a declaration that escrow is production-ready.

## Executive decision

Keep buyer-to-seller escrow disabled. The current application supports auctions, bids, deal coordination, delivery terms, disputes, evidence, reviews, and a separate USDT placement-fee flow. It does **not** yet implement a complete buyer-funds escrow lifecycle or automated seller payouts.

The backend payment configuration currently returns:
- `enabled: false`
- `status: integration_pending`
- `external_transfers_allowed: false`

The Mini App also presents escrow as offline. Preserve these fail-closed controls until all release and refund paths are independently verified.

## Verified current capabilities

- Auction bidding is serialized by locking the auction row; seller self-bids are rejected and bid rate limiting is present.
- A unique deal is created per auction.
- Buyer/seller deal coordination includes delivery terms, acceptance by both participants, shipping, receipt confirmation, cancellation requests, disputes, evidence and reviews.
- Deal evidence is limited by MIME type and size at the API boundary; only participants can upload evidence to a disputed deal.
- Admin dispute resolution refuses to resolve a deal as an ordinary dispute when `payment_status == funded`.
- A separate premium-placement invoice can be created and checked against TONAPI Jetton history. The placement fee is 25 USDT and is not buyer-to-seller escrow.
- Escrow registration is admin-only, testnet-only, and remains `unverified`; registration does not enable checkout.

## Critical gaps before real-money buyer/seller trading

### P0 — Escrow state machine and on-chain settlement

1. Define a single authoritative deal-payment state machine. At minimum distinguish:
   - `not_started`
   - `awaiting_funding`
   - `funded`
   - `release_pending`
   - `released`
   - `refund_pending`
   - `refunded`
   - `expired_funded`
   - `disputed` (deal/dispute state must not be confused with payment state)
   - `failed` / `manual_reconciliation`
2. Implement an idempotent TON event ingestion/reconciliation worker. It must verify finalized traces and exact Jetton master, escrow Jetton wallet, sender, recipient, atomic amount, query ID, trace identity, and contract state. Never infer funding from a wallet-connect callback or client-provided transaction hash alone.
3. Persist raw provider identifiers and normalized verification results. Handle provider pagination, rate limits, retries, reorg/finality policy, duplicate events, out-of-order events, and manual reconciliation.
4. Implement seller release and buyer refund as actual contract operations, with a signer/authorization design, nonce/query-id uniqueness, transaction submission, confirmation polling, bounce handling, and durable retry semantics.
5. Verify the *recipient-side result* of every outgoing transfer. A successful request or outbound message is not proof that the seller or buyer received tokens.
6. Ensure dispute opening freezes release; resolve funded disputes only through the audited on-chain resolver/refund/release workflow.

### P0 — Ledger and money movement

1. Separate accounting entries from chain movements. An accrued commission row is not collected revenue; a payout intent is not a payout.
2. Use an append-only double-entry ledger with explicit accounts for buyer funds held, seller payable, platform commission payable/revenue, refunds, network fees, and reconciliation adjustments.
3. Record every ledger posting with a unique idempotency key and immutable source reference. Enforce balanced postings in one database transaction.
4. Reconcile ledger balances against escrow contract balances and confirmed chain transfers.
5. Define fee basis, rounding, token decimals, who pays network fees, partial refunds, and treatment of failed/late transfers before coding the payout path.

### P0 — Production safety gates

- Keep production escrow disabled until contract audit, independent testnet acceptance, adversarial tests, operational runbooks, and a controlled mainnet rollout are complete.
- No manual admin action may mark funds as released/refunded without matching verified chain evidence.
- Require multi-party approval for sensitive resolver or treasury actions; keep signing keys outside application configuration and logs.
- Add alerting for stuck funding/release/refund states, unexpected contract balances, duplicate transaction attempts, and reconciliation drift.

## P1 — Application and data integrity

### Database migrations

The current backend initializes tables and applies several inline `ALTER TABLE` changes during application startup. Introduce versioned migrations (Alembic or an equivalent controlled migration system), test upgrades from a copy of the current production schema, and define a rollback/forward-fix policy. Do not run schema-changing migrations concurrently from every application replica.

### Deal lifecycle

- Add explicit transition validation in one service layer rather than scattering state strings across route handlers.
- Add expiry/timeout policies for winner response, seller confirmation, delivery agreement, shipping, and receipt.
- Add a safe cancellation path for every pre-funded state and a separate refund path for every funded state.
- Preserve the current rule that only the other participant can accept a cancellation request.
- Make notifications transactional via an outbox so a committed state change cannot silently lose its notification.

### Auction integrity

- Add property/concurrency tests for simultaneous bids, close-vs-bid races, anti-sniping extensions, duplicate close calls, and unique winner selection.
- Confirm that a closed/expired auction cannot accept a bid even under concurrent requests.
- Define deterministic tie-breaking and winner-selection rules in tests and user-facing terms.

### API and file handling

- Add request size limits at the reverse proxy and application layer for uploads.
- Inspect actual file signatures rather than trusting only client-supplied MIME type; consider malware scanning and object storage instead of database blobs.
- Add pagination to admin and user lists, audit-log retention, and structured operational logging with sensitive data redaction.
- Add rate limits for chat, evidence downloads, dispute creation, reports, and expensive blockchain verification endpoints.

## P1 — Test strategy and release criteria

Required automated coverage before escrow can be enabled:

- State-machine transition matrix, including invalid transitions.
- Duplicate and concurrent funding events; duplicate release/refund commands.
- Exact token master, amount, sender, recipient, query ID and escrow wallet mismatch cases.
- Failed, bounced, incomplete, emulated, delayed and out-of-order TON traces.
- Late deposits and funding after expiry.
- Contract balance vs ledger reconciliation, including partial/failed outgoing transfers.
- Dispute freeze and 2-of-3 resolver authorization.
- Database migration from the currently deployed schema.
- End-to-end testnet deal: buyer funds → verified escrow → seller ships → buyer confirms → seller payout confirmed on-chain; plus cancellation/refund and dispute paths.

Release gate: all tests pass in CI; testnet run is independently reproducible; no critical/high unresolved audit findings; operational monitoring and recovery runbooks are approved.

## Suggested implementation order

1. Freeze and document current API/state behavior; add transition-matrix tests.
2. Introduce versioned DB migrations and the outbox pattern.
3. Implement the ledger schema and invariant tests without enabling transfers.
4. Finish contract and independent on-chain verification, including outgoing settlement proof.
5. Build the reconciliation worker and idempotent event processing on testnet.
6. Implement payout/refund command orchestration and signer controls on testnet.
7. Complete adversarial end-to-end testnet runs and independent review.
8. Enable mainnet only behind an explicit feature flag and staged limits after sign-off.

## Explicit non-goals for this change

- This plan does not deploy a contract, activate checkout, move funds, change Railway variables, or enable mainnet payments.
- The premium-placement payment flow must remain clearly distinguished from buyer/seller escrow.
- No claim is made here that the existing code has passed a complete security audit.
