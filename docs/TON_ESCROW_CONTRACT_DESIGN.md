# OneStop Auction — TON escrow contract design

Status: **design and implementation are intentionally separate**. The contract source is an intake/dispute prototype only. No escrow contract is deployed, no testnet acceptance has been completed, and production checkout is disabled.

## Related architecture decision

The proposed 2-of-3 resolver is documented separately in [TON arbitration multisig ADR](TON_ARBITRATION_MULTISIG_ADR.md). It is an architecture decision only; no resolver has been integrated or deployed.

## Toolchain

The prototype uses Tolk + Acton. Compiler/toolchain versions are pinned in `contracts/Acton.toml` and CI.

## Implemented in the current prototype

The current contract (`contracts/contracts/OneStopEscrow.tolk`) implements:

- A TEP-74 `transfer_notification` message with opcode `0x7362d09c`.
- Sender address equality against the preconfigured expected escrow Jetton wallet.
- Exact Jetton base-unit amount validation.
- Presence and equality of the original transfer initiator against the configured buyer.
- Equality of the funding query ID against the configured funding query ID.
- A one-way state transition from `STATUS_AWAITING_FUNDING` to `STATUS_FUNDED`.
- A participant-only dispute freeze from `STATUS_FUNDED` to `STATUS_DISPUTED`.
- Buyer-only receipt confirmation that initiates a TEP-74 payout request to the seller.
- Two-party cancellation: one participant requests cancellation and the other accepts; acceptance initiates a TEP-74 refund request to the buyer.
- A resolver-decision message gate that checks the configured resolver address, deal ID, exact amount, permitted recipient, action, nonce and expiry before initiating payout or refund.
- A unique settlement query ID and explicit `PAYOUT_PENDING` / `REFUND_PENDING` states.
- Bounce recovery for a rejected *initial request* from the configured Jetton wallet: the escrow restores its prior logical state and clears the pending operation.
- A getter exposing dispute and settlement metadata.
- A one-time post-deployment Jetton-wallet configuration message, restricted to the configured deployer/configurator address. Funding is rejected until this address is set. This avoids the circular dependency that would arise if the Jetton wallet address were embedded in the escrow's own StateInit.

**Important boundary:** the escrow authenticates resolver decisions by exact sender-address equality; it does not introspect the resolver's code or prove its threshold configuration itself. A CI integration test now deploys the pinned upstream TON Multisig V2.1 with three signers and threshold two, submits an order, verifies that one approval does not execute it, and verifies that the second independent approval sends the decision into the escrow and initiates the Jetton transfer request. The upstream source is pinned to commit `d721c3179696b453a9490fcfd2f30770f8c234b4`. The 31 escrow tests include a rejecting-wallet mock that verifies bounced payout and refund requests return the escrow to its prior funded state, preserve the cancellation request when applicable, and reject replayed operation IDs while allowing a new-ID retry. The resolver is still not deployed or testnet-accepted. The contract does not mark a payout/refund terminally complete; pending states remain pending until an independent backend verifier is implemented. Fail-closed verifier primitives now exist in `backend/app/ton_escrow_verifier.py`: they match recipient-side Jetton history by master, source/destination, exact base-unit amount, query ID, trace ID and transaction ID, then require a completed non-emulated trace with successful escrow/recipient Jetton-wallet transactions. These primitives have unit tests but are not yet connected to deal records, TONAPI polling, or a background settlement worker; they must not be treated as production settlement verification yet.

The current source still does **not** parse or validate a deal ID or nonce from the funding forward payload. It does not enforce a funding deadline. It records the dispute opener and checks the one-time configured Jetton wallet address, but does not itself query or authenticate the Jetton master that derived that address. The deployer must first deploy the escrow, then derive the Jetton wallet via the allowlisted master’s `get_wallet_address(escrow_address)` method, independently verify the result, and submit the one-time configuration message. Those checks remain deployment/backend responsibilities until explicitly implemented on-chain.

## Not implemented

The following items are design requirements, not current capabilities:

- Per-deal deployment factory and immutable constructor validation.
- On-chain Jetton master verification or proof of expected-wallet derivation.
- Forward-payload deal ID / nonce validation.
- Funding or decision expiry.
- Production deployment and configuration of the actual 2-of-3 resolver. The escrow authenticates the configured address; deployment must ensure that address is the audited Multisig V2.1 contract with threshold 2 and exactly three independent signers.
- Recipient-side settlement confirmation and backend verifier that transitions a deal to terminal `RELEASED` / `REFUNDED`.
- Recovery when the recipient Jetton wallet or a downstream message fails after the sender Jetton wallet has accepted the transfer request.
- Safe retry/reconciliation for ambiguous downstream outcomes.
- Funding deadline and funding-payload deal ID / nonce validation.
- On-chain proof that the one-time configured Jetton wallet was derived from the allowlisted USDT master; currently this is a deployment/backend verification gate.
- Full end-to-end transaction reconciliation and production backend verifier for finalized on-chain events.

Do not deploy the current prototype or send funds to it. It has no release/refund path and could permanently strand funds.

## Target deployment topology

The preferred target is one immutable escrow instance per deal. Constructor/deployment data should bind:

- unique 256-bit deal identifier;
- buyer and seller wallet addresses;
- allowlisted USDT Jetton master address;
- configurator/deployer address authorized to set the Jetton wallet exactly once;
- exact expected amount in Jetton base units;
- unique funding query ID and funding deadline;
- exact resolver contract address.

After deployment, derive the escrow's Jetton wallet from the allowlisted master using `get_wallet_address(escrow_address)`, verify it against the expected master, and call the one-time `ConfigureJettonWallet` message from the configured deployer address. The expected Jetton wallet is deliberately not part of StateInit: its address depends on the escrow address, so embedding it in StateInit would create a circular address calculation.

The browser must never choose the token master or authoritative Jetton wallet. Token symbol, ticker and metadata are display-only. The configured master address is the token identity. The current prototype stores only the expected Jetton wallet and cannot prove the master relationship itself.

## Target funding validation

The contract and backend verifier validate the TEP-74 notification sender, exact amount, original buyer, unique funding query ID, state and on-chain funding expiry. A matching deposit arriving after expiry is recorded as `EXPIRED_FUNDED`; it is not seller-releasable and only the buyer can initiate a refund. The backend must still correlate the funding intent to the deal and independently verify the full finalized trace. The target design must also define explicit handling for partial, excess, malformed and duplicate transfers. Payload validation must be implemented and tested before the design is described as live.

## Target state machine

The intended state machine is:

- `AWAITING_FUNDING` → `FUNDED`: only after a valid, independently verified Jetton notification.
- `AWAITING_FUNDING` → `EXPIRED_FUNDED`: a valid buyer transfer notification arrives after the on-chain funding deadline; only the buyer may initiate a refund.
- `AWAITING_FUNDING` with no deposit remains un-funded after the deadline; the backend must expire the invoice and never accept a late user callback as proof of payment.
- `FUNDED` → `DISPUTED`: either participant opens a dispute; all automatic release paths stop.
- `FUNDED` → `PAYOUT_PENDING`: buyer confirms receipt.
- `FUNDED` → `REFUND_PENDING`: one party requests cancellation and the other accepts.
- `DISPUTED` → pending payout/refund: current prototype accepts a correctly bound decision from the configured resolver address; 2-of-3 multisig integration is still outstanding.
- `PAYOUT_PENDING` → `RELEASED`: only after the outgoing Jetton transfer is independently verified as completed. This transition is not implemented.
- `REFUND_PENDING` → `REFUNDED`: only after the outgoing Jetton transfer is independently verified as completed. This transition is not implemented.
- Failed/bounced settlement remains pending or enters an explicit recoverable failure state; it must never be represented as a completed payout/refund.

The current prototype has numeric states 0 (`AWAITING_FUNDING`), 1 (`FUNDED`), 2 (`DISPUTED`), 3 (`PAYOUT_PENDING`), 4 (`REFUND_PENDING`) and 5 (`EXPIRED_FUNDED`). Terminal release/refund states are not yet implemented. The per-deal `fundingExpiresAt` is immutable; a late deposit is held in state 5 rather than rejected, because the recipient Jetton wallet may already have credited the escrow wallet before its owner notification is processed.

## Target arbitration model

Use a separately deployed 2-of-3 resolver or an established, reviewed multisig implementation. The escrow must accept a decision only from the exact resolver address fixed at deployment. Each decision must bind the deal ID, direction (release/refund), exact amount, unique nonce and expiry. Duplicate, expired, wrong-deal, wrong-amount and wrong-resolver decisions must fail. No unilateral platform-admin override is permitted.

Do not create an unaudited bespoke multisig merely to complete the feature. First validate the official Acton/Tolk multisig implementation and its message/authorization semantics, then integrate it behind a narrow resolver interface and test it independently.

## Outbound Jetton settlement — critical asynchronous behavior

The escrow owner initiates a Jetton transfer by sending the standard TEP-74 `transfer` request (opcode `0x0f8a7ea5`) to its own Jetton wallet. This request is **not proof that the recipient received the Jettons**. The Jetton wallet and recipient wallet process subsequent asynchronous messages.

Therefore:

1. Record an operation as pending with a unique operation/query ID before dispatch.
2. Never set `RELEASED` or `REFUNDED` merely because an outbound message was queued or the escrow's transaction succeeded.
3. Reconcile the complete downstream transaction chain and recipient-side Jetton balance/event evidence using an independent indexer/provider.
4. Treat bounce, timeout, provider disagreement or missing downstream evidence as unresolved; fail closed.
5. Make retries idempotent and use a new operation/query ID only after proving that the prior operation did not settle.
6. Account for Jetton wallet deployment, forward TON amount, fees, storage reserve and excess handling.

A bounce at a downstream wallet does not automatically give the escrow contract a reliable final outcome signal. The exact recovery protocol must be demonstrated in emulation and testnet before funds are accepted.

## Backend verifier requirements

The backend must never mark a deal funded from a browser callback or user-submitted transaction hash alone. It must independently verify finalized chain data, including:

- exact escrow contract address and expected deployed code hash;
- configured USDT master and independently derived escrow Jetton wallet;
- buyer, seller, deal/query correlation and exact integer amount;
- successful notification and escrow state transition;
- unique transaction/event consumption for the deal;
- sufficient finality and no conflicting/reorged data.

Persist transaction hashes, logical times, masterchain/block sequence metadata, parsed event data and verifier version. Provider/indexer outages or stale/incomplete data must fail closed. A client-supplied hash is only a lookup hint, never proof.

## Required tests before testnet acceptance

1. Correct buyer funds the exact amount with the canonical USDT testnet Jetton.
2. Wrong master / fake Jetton wallet is rejected.
3. Wrong buyer, amount, deal ID, nonce and malformed payload are rejected.
4. Duplicate notification and replay cannot fund twice.
5. Partial and excess transfers cannot silently satisfy an invoice.
6. Buyer-approved seller payout completes exactly once.
7. Mutual cancellation refund completes exactly once.
8. Either participant can freeze a funded deal; no payout occurs while disputed.
9. A valid 2-of-3 resolver decision selects exactly one settlement path.
10. Wrong resolver, wrong deal, wrong amount, expired and duplicate decisions fail.
11. Successful payout and refund are verified across the full asynchronous Jetton transaction chain.
12. Recipient-wallet failure/bounce remains recoverable and never creates false terminal success.
13. Insufficient TON fees and storage reserve are handled safely.
14. Expiry prevents late funding.
15. Backend outage/stale indexer data leaves API status not-funded / unresolved.
16. Two independent wallets complete the full testnet journey.

## Release gates

- Reproducible build and sandbox suite pass in CI.
- Full outbound settlement, resolver and recovery logic are implemented and tested.
- Testnet end-to-end acceptance succeeds with independent wallets and an independent indexer.
- Contract source, compiler version, reproducible build, code hash and deployment parameters are published.
- Independent smart-contract audit is complete; all critical/high findings are resolved.
- Legal and operational review approves the escrow and dispute model for launch jurisdictions.
- A separately reviewed backend change enables production checkout only after every gate passes.

Until all gates pass, production checkout remains disabled and seller shipment remains blocked until a trusted verifier confirms funding.
