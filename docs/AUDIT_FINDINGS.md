# Independent security audit findings

**Audited revision:** `e5f9b82c7179f122cd357a7ac8337d86efed98f7`  
**Scope:** TON escrow prototype, off-chain verifier, escrow registry, and premium-placement payment path.  
**Release posture:** Testnet-only. Buyer/seller escrow and real payouts remain disabled.

This document records the independent audit findings and remediation status represented by this patch. “Fixed” below means the specific off-chain validation issue is addressed; it does not mean the escrow system is production-ready.

## High

- **H1 — Mismatched incoming Jetton transfers can become stuck.** A transfer with incorrect `query_id`, amount, initiator, or `forward_ton_amount=0` can credit the escrow Jetton wallet while the contract remains in `AWAITING_FUNDING`, with no recovery path. **Open / release blocker.** Add a reviewed `recover-mismatched` operation with safe authorization and accounting.
- **H2 — Jetton wallet authenticity is not independently established.** Registration does not independently derive the Jetton wallet from an allowlisted master or verify wallet code/getter state; the contract does not store the master and relies on configurator-supplied data. **Open / release blocker.** Add independent derivation and on-chain code/getter verification.

## Medium

- **M1 — TON address string comparisons are not canonicalized.** **Addressed in this patch** by canonical raw/base64 normalization with CRC16-XMODEM validation in the off-chain verifier.
- **M2 — Operation transaction IDs are not linked to transactions in the trace.** **Addressed in this patch when the trace contains transaction hashes.** If a legacy trace contains no transaction hashes, the existing compatibility behavior is retained.
- **M3 — No explicit masterchain-finality gate.** **Open.** Add an explicit finality check before treating settlement as final.
- **M4 — Unbounded recursive trace traversal.** **Addressed in this patch** with maximum trace depth and node-visit guards.
- **M5 — Non-monotonic `operationId` in `beginSettlement`.** **Open.** Enforce monotonicity and replay resistance in the contract.
- **M6 — No seller release timeout.** **Open.** Define a bounded release window and safe timeout/recovery behavior.
- **M7 — CORS defaults to wildcard origin with credentials.** **Open.** Restrict origins to an explicit allowlist and validate deployment configuration.
- **M8 — Off-chain administrator is not protected by m-of-n authorization.** **Open.** Require threshold authorization for privileged escrow actions.
- **M9 — Premium placement can use the mainnet payment path without `TONAPI_TOKEN`.** **Open; direct inspection required.** Missing API credentials can expose the endpoint to provider rate-limit denial of service. Inspect `placement_transfer_matches_invoice` and enforce robust provider authentication, quotas, and failure handling.

## Low

- **L1 — `forwardTonAmount=1` dust value.** **Open.** Review minimum forwarding value and network-fee assumptions.
- **L2 — `cancellationRequestedBy` is not cleared after bounce.** **Open.** Reset the field on the appropriate bounce/recovery transition.
- **L3 — Auction bids have no upper bound.** **Open.** Add bounded input validation and abuse controls.
- **L4 — Workchain allowlist is too broad.** **Addressed in this patch** by restricting accepted raw registry addresses to workchains `-1` and `0`.
- **L5 — Address collisions between Jetton wallet, buyer, seller, contract, and master are not rejected.** **Addressed in this patch** by requiring the Jetton wallet address to differ from the contract, buyer, seller, and Jetton master.
- **L6 — Concurrent registration can produce HTTP 500 instead of 409.** **Open.** Handle uniqueness conflicts and return a deterministic conflict response.
- **L7 — `auth_date` validity window is 24 hours.** **Open.** Review and shorten the authentication freshness window as appropriate.

## Additional participant binding

The registry now accepts optional `expected_buyer` and `expected_seller` values. When supplied by a trusted deal-participant source, the registered buyer/seller wallet addresses must match those values. The arguments remain optional for backward compatibility; callers must pass them to enforce participant binding.

## Release blockers / required follow-up

1. Resolve H1 and H2 with an independently reviewed contract and wallet-authenticity design.
2. Add the M3 masterchain-finality gate, M5 monotonic operation IDs, and M6 seller release timeout.
3. Implement a reconciliation worker with a database `UNIQUE(tx_hash)` constraint and compare-and-swap state transitions.
4. Complete testnet end-to-end settlement using two independent wallets.
5. Obtain an external smart-contract audit and legal review before any mainnet deployment or real-value settlement.

## Scope of this patch

- Testnet-only hardening of off-chain address normalization, trace verification, and registry validation.
- No changes to `backend/app/main.py`, contract source, or existing tests.
- No mainnet escrow enablement, real payouts, private keys, or seed phrases.
- Existing buyer/seller escrow remains disabled; this patch does not authorize production settlement.
