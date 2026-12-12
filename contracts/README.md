# TON escrow prototype

This folder is an isolated Acton/Tolk contract project for OneStop Auction.

## Upstream reference implementations

The project pins the official TON reference contracts as a Git submodule:
- Repository: https://github.com/ton-blockchain/acton-contracts
- Pinned revision: `d721c3179696b453a9490fcfd2f30770f8c234b4`
- License: MIT (upstream)

The pinned source is used directly by the Acton build and emulator tests:
- `jetton-v2.1`: official TEP-74/TEP-89 Jetton minter and wallet implementation, including wallet-balance debit/restore and bounce handling.
- `multisig-v2.1`: official threshold multisig and order contracts, including distinct signer approvals, sequence numbers, expiration, and one-time execution.
- OneStop's integration tests exercise the official Jetton wallet in the recovery flow and the official 2-of-3 multisig in resolver authorization.

Initialize the source after cloning this repository:

```sh
git submodule update --init --recursive
```

Do not silently upgrade the pinned revision. Review upstream changes, update the pin deliberately, and run both upstream regression suites plus all OneStop tests.

## Current implementation boundary

The current source is a **settlement-initiation prototype**:
- accepts a TEP-74 Jetton transfer notification only from the preconfigured escrow Jetton wallet;
- checks exact integer amount, buyer address, unique query ID, one-time funding state, and an immutable funding deadline;
- records a correctly matched late Jetton deposit as `EXPIRED_FUNDED` (never seller-releasable) and lets only the buyer initiate its refund;
- allows either participant to freeze a funded deal into a disputed state;
- lets the buyer initiate seller payout after receipt confirmation;
- supports a two-party cancellation request/accept flow that initiates a buyer refund;
- accepts a tightly bound resolver decision from the configured resolver address; a CI integration test deploys the pinned upstream Multisig V2.1 at threshold 2-of-3 and proves that one approval is insufficient while two approvals trigger the escrow action;
- sends standard TEP-74 Jetton transfer requests and records explicit payout/refund pending states;
- restores the prior logical state if the initial transfer request itself bounces from the configured Jetton wallet;
- permits the configured 2-of-3 resolver to restore a pending payout/refund to its original FUNDED, DISPUTED or EXPIRED_FUNDED state after the backend independently verifies a downstream Jetton transfer failure, binding the recovery to the exact deal, pending operation ID, monotonic nonce, and expiry.

It does **not** independently inspect resolver code or signer configuration on-chain; production deployment must set the resolver address to the reviewed 2-of-3 Multisig V2.1 instance. It does not independently confirm recipient-side settlement, automatically detect downstream transfer failures, or implement the production backend verifier/recovery workflow. Funding expiry is enforced on-chain; a matching late deposit is held in a buyer-refundable state rather than being rejected after the Jetton wallet may already have credited the escrow. The resolver recovery method is a manual authorization primitive only: it must never be called until an independent indexer proves the exact failed settlement and that the tokens remain in the escrow Jetton wallet. The 2-of-3 flow is integrated and emulator-tested, but no resolver or escrow is deployed/testnet-accepted. It is not audited and must not be deployed or used to receive funds. Production payments remain disabled.

## Testnet deployment scripts

These scripts are manual. Run them only after configuring Acton for TON Testnet. They use wallet names in the local Acton wallet store; never put private keys in the repository.

1. Import/fund the deployer wallet in the local Acton wallet store. Obtain the three arbiters’ public addresses; they must be distinct. Buyer and seller only need public wallet addresses for deployment. Each arbiter keeps their own private key and imports it locally when approving an order.
2. Deploy the resolver with three distinct public arbiter addresses: `ARBITER_1_ADDRESS=<address> ARBITER_2_ADDRESS=<address> ARBITER_3_ADDRESS=<address> acton script scripts/deploy-resolver.tolk --net testnet`. The build embeds the Order contract code, so no privileged library publication is required. Record the printed `MSIG_ADDRESS`.
3. Deploy and configure an escrow for one deal:

```sh
MSIG_ADDRESS=<deployed resolver address> \\
ARBITER_1_ADDRESS=<arbiter 1> ARBITER_2_ADDRESS=<arbiter 2> ARBITER_3_ADDRESS=<arbiter 3> \\
USDT_MASTER_ADDRESS=<verified TON Testnet Jetton master> \\
ESCROW_BUYER_ADDRESS=<buyer wallet> ESCROW_SELLER_ADDRESS=<seller wallet> \\
ESCROW_DEAL_ID=1 ESCROW_AMOUNT_ATOMIC=25000000 ESCROW_FUNDING_QUERY_ID=1001 \\
ESCROW_FUNDING_EXPIRES_AT=$(($(date +%s)+1800)) \\
acton script scripts/deploy-escrow.tolk --net testnet
```

The script verifies that the resolver has threshold 2 and three signers, deploys the escrow with no Jetton wallet embedded in StateInit, calls the selected master’s `get_wallet_address(escrow_address)`, and sends the one-time wallet configuration from the deployer. It then checks the deployed getter state against the intended deal.

4. To propose a dispute decision, set `ESCROW_ACTION=1` for seller payout or `ESCROW_ACTION=2` for buyer refund:

```sh
MSIG_ADDRESS=<resolver> ESCROW_ADDRESS=<escrow> ESCROW_ACTION=1 \\
ESCROW_OPERATION_ID=2001 ESCROW_DECISION_NONCE=1 \\
acton script scripts/propose-resolver-decision.tolk --net testnet
```

5. Have two different arbiters approve the printed order. Each arbiter runs the script using their own wallet store:

```sh
MSIG_ADDRESS=<resolver> MSIG_ORDER_SEQNO=<printed seqno> MSIG_SIGNER_INDEX=0 \\
acton script scripts/approve-resolver-order.tolk --net testnet

MSIG_ADDRESS=<resolver> MSIG_ORDER_SEQNO=<printed seqno> MSIG_SIGNER_INDEX=1 \\
acton script scripts/approve-resolver-order.tolk --net testnet
```

The second distinct approval triggers the escrow decision. These scripts are deployment tooling, not a production release: recipient-side verification, downstream failure recovery, full Testnet acceptance, and independent audit are still required. Late deposits are held in `EXPIRED_FUNDED` and require buyer refund. Do not use real USDT.

## Build and test

Install Acton from the official TON toolchain and initialize the pinned upstream submodule:

```sh
git submodule update --init --recursive
cd contracts
acton build
acton wrapper OneStopEscrow -o wrappers/OneStopEscrow.gen.tolk
acton wrapper TestRejectingJettonWallet -o wrappers/TestRejectingJettonWallet.gen.tolk
acton wrapper JettonMinter -o vendor/acton-contracts/jetton-v2.1/wrappers/JettonMinter.gen.tolk
acton wrapper JettonWallet -o vendor/acton-contracts/jetton-v2.1/wrappers/JettonWallet.gen.tolk
acton wrapper Multisig -o vendor/acton-contracts/multisig-v2.1/wrappers/Multisig.gen.tolk
acton wrapper Order -o vendor/acton-contracts/multisig-v2.1/wrappers/Order.gen.tolk
acton check --enable-only E001,E002,E004,E031 OneStopEscrow
acton check --enable-only E001,E002,E004,E031 TestRejectingJettonWallet
acton check --enable-only E001,E002,E004,E031 tests/escrow.test.tolk
acton check --enable-only E001,E002,E004,E031 tests/escrow_jetton_recovery.integration.test.tolk
acton check --enable-only E001,E002,E004,E031 tests/resolver_multisig.integration.test.tolk
acton fmt --check contracts tests scripts
acton test tests --backtrace full
(cd vendor/acton-contracts && sed -i 's/acton = "1.2.0"/acton = "1.2.1"/' Acton.toml && acton test multisig-v2.1 && acton test jetton-v2.1/tests)
```

CI runs all OneStop contract tests and both pinned upstream regression suites under the repository's Acton 1.2.1 toolchain. The upstream source is MIT-licensed; see its own LICENSE file in the submodule.

## Deployment invariants for the next iteration

- Deploy one immutable escrow instance per deal.
- The constructor data must bind the deal ID, buyer, seller, expected amount in Jetton base units, funding query ID, funding expiry, configurator address, and arbitration multisig address.
- Deploy the escrow first, then derive its Jetton wallet from the allowlisted USDT master using `get_wallet_address(escrow_address)`. Verify the derivation independently and submit the one-time `ConfigureJettonWallet` message from the configured deployer address. The Jetton wallet is deliberately configured after deployment to avoid a circular StateInit/address dependency; never trust a browser-provided wallet address.
- Use the official TEP-74 transfer notification opcode `0x7362d09c`; validate the notification sender wallet and the original sender separately.
- A client transaction hash is never proof of payment.
- Deploy the pinned 2-of-3 multisig on Testnet, verify the exact signer addresses and resolver address, and exercise real Testnet orders with independent wallets.
- Add recipient-side settlement verification and downstream failure/recovery handling.
- Add funding payload correlation and Jetton-master wallet derivation verification. The funding deadline and late-deposit buyer-refund state are now enforced in the contract.
- Complete testnet acceptance and independent security review before any real funds are accepted.

See [the contract design and release gates](../docs/TON_ESCROW_CONTRACT_DESIGN.md).

## Remaining settlement and dispute gates

The next contract revision must not infer successful delivery or payout merely because an outgoing
message was queued. Jetton transfers are asynchronous multi-contract flows. The escrow must track
a pending operation and the backend must verify the resulting on-chain transactions/events before
showing a terminal status.

### Required state machine

- `AWAITING_FUNDING`: only the configured USDT Jetton wallet may fund; buyer, amount and unique
  query ID must match.
- `FUNDED`: funds are held by the escrow's Jetton wallet; no participant may withdraw unilaterally.
- `EXPIRED_FUNDED`: a correctly matched Jetton transfer arrived after the funding deadline; seller payout is disabled and only the buyer may initiate a refund.
- `DISPUTED`: funds remain frozen pending a valid arbitration decision.
- `PAYOUT_PENDING` / `REFUND_PENDING`: a threshold-authorized decision has been accepted and
  the outbound Jetton transfer has been initiated.
- `RELEASED` / `REFUNDED`: terminal states only after independently verified on-chain completion.
- Initial Jetton-wallet request bounce: the current prototype restores the prior logical state, including `EXPIRED_FUNDED` for a late-funding refund.
- `PAYOUT_BOUNCED` / `REFUND_BOUNCED` for downstream recipient-wallet failures are not implemented; funds must
  remain recoverable and a retry must use a new operation/query ID without double-settlement.

### Arbitration model

Use a separate 2-of-3 multisig resolver (buyer-appointed neutral, seller-appointed neutral, platform
dispute operator, or another explicitly agreed arrangement). The escrow stores the resolver address
and accepts a decision only from that exact contract. No unilateral platform-admin override is
allowed. The resolver must bind each decision to the deal ID, direction (release/refund), amount,
nonce, and expiry; duplicate decisions must fail.

### TEP-74 outbound transfer requirements

The prototype now sends the standard Jetton wallet `transfer` request (opcode `0x0f8a7ea5`)
to its own Jetton wallet, with recipient, amount, response destination, forward TON amount and
payload. This only initiates the asynchronous transfer. Production still needs to account for
wallet fees, recipient-wallet deployment, downstream bounce behavior, storage reserve, and
excesses. The escrow must not mark a deal released/refunded on message dispatch alone.

### Release gate

Before any testnet or mainnet funds are accepted, implement end-to-end emulation tests for successful
payout, successful refund, failed recipient-wallet transfer/bounce recovery, duplicate resolver
decision, wrong resolver, expired decision, insufficient TON for fees, and replayed Jetton
notifications. Then deploy only to testnet, verify with independent wallets and an independent
indexer, and obtain an external security review. Mainnet remains disabled until those gates pass.

### Resolver-authorized settlement failure recovery

`ResolverSettlementFailure` is a manual recovery message, not an automatic chain oracle. It is accepted only from the escrow's configured resolver multisig while the escrow is in `PAYOUT_PENDING` or `REFUND_PENDING`. The message binds the deal ID, exact pending settlement query ID, a strictly increasing resolver nonce, and an expiry. On acceptance the contract restores the saved `FUNDED` or `DISPUTED` origin state and clears only the active settlement fields; the last operation ID and resolver nonce remain consumed.

Operational rule: submit this message only after the backend's independent TON indexer has verified the complete downstream bounce/failure trace and confirmed that the full expected Jetton amount is still held by the escrow's Jetton wallet. A resolver signature is not itself evidence that the Jettons returned. If recipient-side settlement succeeded, do not recover/reset the state. The backend still needs durable evidence, idempotent orchestration, and operator alerts before this method can be used in production.

### Funding deadline and late deposits

Each escrow stores an immutable `fundingExpiresAt` timestamp. A valid funding notification received on or before that timestamp enters `FUNDED`. A matching transfer notification received after expiry is recorded as `EXPIRED_FUNDED`; it cannot be released to the seller, and only the buyer may initiate the Jetton refund. If the initial refund request bounces, the escrow restores `EXPIRED_FUNDED` so the buyer can retry with a fresh operation ID. This does not replace backend verification of the eventual recipient-side refund.
