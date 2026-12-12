# Upstream auction and escrow reuse review

Review date: 2026-12-12

This review records source-level checks before any third-party contract is copied, vendored, or made part of the payment path. A public repository and a passing test badge are not, by themselves, evidence of production security.

## Decision summary

| Candidate | What it provides | Reuse decision |
|---|---|---|
| [Webdom Tolk contracts](https://github.com/webdom-market/webdom-contracts) | Single/multiple TON and Jetton English auctions, anti-sniping, prior-bid refunds, finalization and TypeScript wrappers/tests | Do not copy or vendor yet: GitHub reports no repository license, and package.json has no license declaration. Review admin upgrade/withdraw permissions and bounce/refund behavior before reconsidering. |
| [Getgems NFT contracts](https://github.com/getgems-io/nft-contracts) | MIT-licensed TON NFT marketplace and auction contracts with tests | Reusable only if OneStop moves to NFT custody. Current implementation is FunC/NFT-specific, not a general auction for catalogue lots or a Jetton escrow replacement. |

| [ENACT Protocol](https://github.com/ENACT-protocol/enact-protocol) | Per-job TON/Jetton escrow with client/provider/evaluator roles, timeout, cancel/refund and payout | MIT repository license is present, but this is a job escrow, not an auction. Do not transplant its contract into OneStop without a separate design review. |
| [TON Acton reference contracts](https://github.com/ton-blockchain/acton-contracts) | Official Tolk Jetton v2.1 and Multisig v2.1 reference implementations | Already pinned and exercised by OneStop CI at `contracts/vendor/acton-contracts`; retain as the canonical token-wallet and multisig references. |

## Webdom: auction candidate

The repository documents:
- Jetton and TON single-item and multiple-item English auctions;
- minimum bid calculation from absolute and percentage increments;
- anti-sniping end-time extension;
- refund of the previous highest bidder;
- seller/marketplace payout and finalization;
- TypeScript wrappers and Jest/Sandbox tests.

The current default-branch commit reviewed was `187e0589f437fe398e3385f4a434e9755d1b4d87`.

Reasons not to copy it yet:
1. GitHub's repository metadata reports `license: null`; its package manifest also has no `license` field. Public visibility does not grant permission to copy source into OneStop.
2. The reviewed Jetton auction contract contains admin code/data/message-management and TON-withdraw permissions under state/time conditions. These powers need a complete privileged-role and upgrade-path review before reuse.
3. Its bounce handler forwards excess value to the seller; this is not, by itself, proof that a failed prior-bid Jetton refund restores auction accounting or the previous bidder's claim.
4. It is domain/NFT-marketplace-specific: domain custody, NFT transfer, marketplace commission, renewal and DeDust payload behavior would need to be removed or safely abstracted for OneStop's lot/deal model.

Useful source entry points for a future, license-cleared review:
- `contracts/auctions/jetton_simple_auction/contract.tolk`
- `contracts/auctions/jetton_simple_auction/README.md`
- `tests/auctions/Jett_onSimpleAuction.spec.ts`
- `contracts/auctions/ton_simple_auction/`

No Webdom source has been copied into OneStop.

## ENACT: escrow candidate

The repository is MIT-licensed and documents a per-job state machine with client, provider and evaluator roles, timeouts, cancellation/refund, dispute and Jetton payout. It reports 56 Jest/Sandbox tests and has a dedicated `contracts/jetton_job.tolk`.

The source-level test review found an important limitation: `tests/JettonJob.spec.ts` uses a treasury contract as `jettonWalletTreasury` and sends a handcrafted transfer notification. This exercises the job contract's notification checks and state transitions, but it is not an integration test with the official TEP-74 Jetton minter/wallet contracts. The contract also accepts a client-configured Jetton wallet address; OneStop's existing path instead derives and verifies the escrow wallet from an allowlisted master.

ENACT's state-machine patterns may inform future design, but its escrow code is not a drop-in replacement for OneStop's buyer/seller auction settlement. No ENACT source has been copied into OneStop.

## What is actually reused in OneStop today

The official TON Acton contracts submodule is pinned at `d721c3179696b453a9490fcfd2f30770f8c234b4`. The current CI runs:
- OneStop contract/emulator tests;
- official upstream Multisig v2.1 regression tests;
- official upstream Jetton v2.1 regression tests.

This is a real upstream dependency, not a reimplementation. The OneStop-specific auction and escrow rules remain separate because neither candidate above has been shown to satisfy OneStop's exact invariants.

## Acceptance checklist before adopting another auction/escrow source

- Explicit compatible license and preserved copyright/license notices.
- Pinned immutable upstream commit and reproducible build.
- Full role/upgrade/admin capability inventory.
- Real TEP-74 wallet integration tests, including notification authenticity, zero-forward behavior, insufficient balance, bounce restoration and recipient-side payout proof.
- Replay, over-claim, state-transition, timeout and re-entrancy/message-order tests.
- Independent review of all payout/refund paths and storage/accounting invariants.
- A written compatibility mapping to OneStop deal IDs, buyer/seller identity, lot lifecycle, fee model and dispute/resolver rules.

Until those checks pass, keep buyer-to-seller escrow checkout disabled. No deployment, mainnet transaction or real payout is authorized by this review.
