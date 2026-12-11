# ADR: 2-of-3 TON dispute resolver

Status: **OneStop integration implemented and emulator-tested against pinned upstream Multisig V2.1; resolver is not deployed or testnet-accepted**.

Date: 2026-12-10

## Decision

Use the upstream TON Acton Contracts **Multisig V2.1** implementation as the starting point for the dispute resolver, rather than writing a bespoke threshold-signature contract.

Upstream source reviewed at commit:
- Repository: https://github.com/ton-blockchain/acton-contracts
- Pinned review commit: https://github.com/ton-blockchain/acton-contracts/commit/d721c3179696b453a9490fcfd2f30770f8c234b4
- Wallet: `multisig-v2.1/contracts/Multisig.tolk`
- Per-order contract: `multisig-v2.1/contracts/Order.tolk`
- Message schemas: `multisig-v2.1/contracts/messages.tolk`
- Test suite: `multisig-v2.1/tests/`

The upstream implementation uses a threshold wallet plus dedicated order contracts. Orders collect signer approvals and execute an action map after the configured threshold is met. The reviewed source includes signer/proposer authorization, order expiry, sequence handling, and fee estimation. It is not a drop-in escrow resolver and must be integrated and tested as a separate subsystem.

## Proposed OneStop configuration

- One resolver wallet per deployment environment, or a carefully isolated resolver per deal if operational/legal review requires it.
- Exactly three independent signer addresses.
- Threshold exactly 2.
- Signer set and threshold fixed for a deal's lifetime; any later signer-set changes must be prohibited for active deals or governed by a separately reviewed rotation process.
- No platform-only signer and no unilateral platform override.
- Each order's expiry must be short and enforced by the multisig order contract.
- The order action sends one internal message to the exact escrow contract address.
- The escrow's USDT Jetton wallet is configured once after escrow deployment by the authorized configurator; it is not embedded in StateInit because that would make the escrow and Jetton-wallet addresses circularly dependent.

## Escrow decision message

The escrow must accept a settlement decision only when `in.senderAddress` equals the resolver wallet address fixed in the escrow's immutable deployment data.

The message must bind all of:
- protocol version and unique operation/query ID;
- exact 256-bit deal ID;
- action: release-to-seller or refund-to-buyer;
- exact Jetton amount in base units;
- recipient address, which must equal the seller for release or buyer for refund;
- expiry;
- decision nonce.

The escrow independently checks every field against its stored deal state. The resolver's threshold authorization does not replace escrow-side validation. Duplicate, expired, wrong-deal, wrong-amount, wrong-recipient, wrong-state and replayed decisions must fail.

## Execution sequence

1. A participant opens a dispute; the escrow freezes the deal.
2. The backend assembles a canonical decision payload from immutable deal data. It does not choose a different recipient or amount.
3. A proposer creates an order through the multisig wallet.
4. Two of the three configured signers approve the same order.
5. The multisig order contract executes its action and sends the decision message to the escrow.
6. The escrow validates the exact resolver sender and every decision field, then records `PAYOUT_PENDING` or `REFUND_PENDING`.
7. The escrow initiates the Jetton transfer using a unique settlement operation ID.
8. The backend independently reconciles the asynchronous Jetton transaction chain. Only confirmed recipient-side completion may produce `RELEASED` or `REFUNDED`.

The multisig order's expiry is an authorization deadline, not proof of settlement. An expired or failed order must not move escrow funds.

## Integration gates

The repository CI checks out the exact upstream commit above, builds Multisig and Order alongside OneStopEscrow, and runs an integration test that creates a real 2-of-3 Multisig V2.1, creates a resolver order, verifies that one signer cannot execute it, then verifies that the second signer causes the resolver message to reach OneStopEscrow and initiate a TEP-74 transfer request. CI also runs the complete upstream `multisig-v2.1` suite separately. The OneStop escrow suite currently has 31 passing tests, including a simulated Jetton-wallet bounce that restores the funded state and preserves the settlement operation ID for replay protection. The Acton dependency uses `embed_code` for Order so deployment does not depend on privileged publication of an external code library. This is emulator integration evidence, not testnet deployment or a security audit.

Before adopting this design in production:
- Vendor or pin the exact upstream source revision and license metadata.
- Build upstream Multisig V2.1 and its Order contract in the same pinned Acton toolchain.
- Run the full upstream test suite, not only OneStop's tests.
- Expand integration tests for stale signer set, duplicate order, wrong escrow target, wrong deal/amount/recipient, replay and conflicting release/refund decisions. The core 1-of-3 rejection and 2-of-3 acceptance path is now covered by the emulator integration test.
- Verify that the multisig emits the expected internal sender address and that the escrow authenticates that exact address.
- Independently review signer custody, key rotation, lost-key recovery, operational availability and dispute governance.
- Obtain external smart-contract audit before testnet funds; testnet acceptance with independent wallets and indexer remains mandatory.

## Explicit non-goals

- No unilateral admin key.
- No automatic payout solely because a timer elapsed.
- No browser callback or backend database flag as authority to release funds.
- No claim that upstream code is audited for OneStop's use case.
- No deployment or payment activation as part of this ADR.

Production checkout remains disabled until the escrow settlement path, resolver integration, backend chain verifier, end-to-end tests, legal review and external audit are complete.
