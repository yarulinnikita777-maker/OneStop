# OneStop Auction — TON USDT escrow release gate

## Production state

**Buyer-to-seller escrow checkout must remain disabled** until the escrow contract and chain verifier are deployed and reviewed. A separate fixed 25 USDT paid-placement fee is live through direct merchant payment at `/api/placements/config`; that fee is not escrow and does not settle an auction purchase. TON Connect wallet approval is not proof of payment: the API must independently verify the on-chain Jetton transfer.

Current API contract:
- `GET /api/payments/config` reports buyer-to-seller escrow readiness and must remain `enabled: false` until every release gate passes.
- `GET /api/deals/{deal_id}/payment` returns escrow payment status to deal participants only.
- `GET /api/placements/config` reports the separate paid-listing fee; it must never be used as evidence that deal escrow is enabled.
- New deals start with `payment_status=not_started`.
- Shipment is rejected unless `payment_status=funded`.
- The API intentionally returns `enabled: false` while the escrow contract and on-chain verifier are absent.

## First payment rail

Use USDT Jetton on TON only for the first release. Do not treat native TON, BTC, ETH, or USDT on other networks as interchangeable. Auction denomination remains a display/auction field; payment asset and network must be explicit.

## Required escrow contract properties

Before accepting mainnet funds, the contract must:
1. Bind each escrow to a unique deal ID and immutable buyer, seller, asset master, amount, and expiry.
2. Accept only the configured USDT Jetton master and validate Jetton wallet sender authenticity.
3. Prevent duplicate funding, replay, overpayment ambiguity, and cross-deal allocation.
4. Keep funds locked until buyer receipt confirmation or a defined dispute/timeout resolution.
5. Support seller release, mutually accepted cancellation/refund, and dispute freeze with explicit authorization rules.
6. Emit deterministic events that the API can verify against finalized TON transactions.
7. Include safe handling for bounced messages, failed transfers, partial/extra payments, and contract upgrades (prefer immutable deployment).
8. Enforce a per-deal funding deadline; a late but otherwise valid Jetton deposit must remain recoverable by the buyer and must never become seller-releasable.
9. Provide a resolver-multisig-only, nonce/expiry-bound recovery from pending payout/refund after an independent verifier proves the downstream Jetton transfer failed and the escrow still holds the funds.
10. Be tested on TON testnet and independently audited before mainnet.

## Required API verifier

The verifier must query a trusted TON indexer/provider, validate transaction finality and destination contract, parse the exact Jetton transfer and escrow event, verify deal ID/amount/asset/sender, and persist the transaction hash with a database uniqueness constraint. Never trust a browser callback, wallet connection state, client-supplied transaction hash, or webhook body without independently checking chain data.

## Required production secrets / release controls

- `TON_ESCROW_CONTRACT_ADDRESS`: audited mainnet contract address.
- `TON_USDT_MASTER_ADDRESS`: canonical USDT Jetton master for TON, independently verified.
- `TONAPI_TOKEN` (or an equivalent trusted indexer credential).
- `TON_ESCROW_AUDIT_APPROVED=true`: explicit release gate after audit and operational sign-off.

These variables alone do not activate checkout. The payment transaction builder, chain verifier, release/refund methods, monitoring, and incident runbook must also be implemented and tested. Do not set a live flag until all gates pass.

## Acceptance tests

- Unauthorized user cannot view or alter payment state.
- Client-supplied fake transaction hash never marks a deal funded.
- Wrong network, token master, amount, recipient, deal ID, or unfinalized transaction is rejected.
- Replaying a valid transaction cannot fund two deals.
- Seller cannot mark shipped before verified funding.
- Buyer confirmation cannot release funds before receipt and dispute checks.
- Dispute freezes release; mutual cancellation refunds only through the escrow contract.
- Provider outage fails closed and does not mark payment successful.
- Testnet end-to-end test with two independent wallets passes before mainnet.

## Operational/legal release blockers

A production marketplace escrow can create custody, money-transmission, sanctions, consumer-protection, tax, and dispute-resolution obligations depending on operating jurisdictions and control over funds. Obtain jurisdiction-specific legal review and operational approval before mainnet custody or release. Do not describe the service as insured, guaranteed, or audited unless that is independently true.


## Downstream settlement failure recovery

The contract now exposes a resolver-multisig-only `ResolverSettlementFailure` message. It can restore `PAYOUT_PENDING` or `REFUND_PENDING` to the exact saved `FUNDED`, `DISPUTED` or `EXPIRED_FUNDED` origin state, but only for the matching deal and active operation ID, with a fresh nonce and unexpired authorization.

This is not a self-verifying proof and must not be triggered by a browser, a user-supplied transaction hash, or a generic timeout. The backend must first inspect the finalized TON trace and recipient-side Jetton-wallet result, then independently confirm that the expected Jetton amount remains in the escrow wallet. Only then may the 2-of-3 resolver approve the recovery. The backend recovery workflow, durable idempotency, and end-to-end testnet evidence remain release blockers.


## Funding expiry behavior

The contract now stores an immutable `fundingExpiresAt`. Exact buyer/amount/query-ID notifications received after that deadline enter `EXPIRED_FUNDED`, not `FUNDED`; seller payout, cancellation, and dispute release paths remain unavailable in that state. Only the buyer can start a refund from `EXPIRED_FUNDED`. The refund stays pending until the backend independently verifies recipient-side Jetton settlement. This prevents late funds from becoming seller-releasable while avoiding the unsafe pattern of rejecting a notification after the Jetton wallet may already have credited the escrow wallet.


## Testnet escrow registry boundary

The backend now has an administrator-only registry endpoint for manually deployed TON Testnet escrows. It validates that the registered master is the configured Testnet USDT master, the atomic amount matches the deal, the funding query ID is non-zero/unique, the funding deadline is in the future, the contract version matches the reviewed prototype, and the buyer/seller addresses are distinct. The record is deliberately stored as `unverified`; registration does not verify the contract getter or Jetton-wallet derivation, does not prove buyer/seller wallet ownership, does not create a funding transaction, and does not enable checkout. A separate on-chain reconciliation worker and wallet-proof flow are still required before any buyer can fund a deal.
