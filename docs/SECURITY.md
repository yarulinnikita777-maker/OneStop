# Security and money movement

## Implemented controls

- Bot token, database credentials and webhook signing secret are deployment secrets; never commit or share them.
- Authenticated write/account endpoints validate Telegram Mini App initData HMAC and reject stale sessions.
- Telegram webhook requests are checked against the configured webhook secret; startup reapplies the webhook secret and Mini App menu/commands.
- Bid writes use PostgreSQL row locks, validate auction state/owner, and enforce a per-user bid rate limit.
- Anti-sniping extends bids in the final two minutes, with a bounded extension count.
- Auction expiry runs in a background worker and creates a deal for the winning bid.
- Seller-only close, deal participant authorization, private evidence access, dispute moderation allowlists and audit events are enforced server-side.
- Premium placement is a separate fixed 25 USDT TON Jetton payment. The API resolves the payer Jetton wallet and verifies the invoice against indexed on-chain transfer history before publishing the listing. Transaction hashes are unique and cannot be reused across invoices.
- The finance ledger records verified placement revenue and accounting-only deal commission accruals.
- Shipping requires payment_status=funded; receipt confirmation now also requires independently verified funding. Funded deals cannot use standard cancellation or manual dispute resolution.
- Buyer-to-seller escrow checkout remains hard-disabled in the API. A connected wallet, client callback or supplied transaction hash cannot mark a deal funded.

## Current money-movement boundary

The only live crypto payment is the fixed 25 USDT premium-listing fee paid directly to the configured merchant wallet. It is not escrow and does not settle an auction purchase.

Buyer-to-seller deal funding, escrow custody, seller payout, refunds and terminal settlement verification are not production-ready. The Tolk contract is a settlement-initiation prototype; it is not deployed, independently audited or accepted on testnet. The backend trace-verification primitives are unit-tested but are not wired to deal records or a settlement worker. Do not ask buyers or sellers to transfer auction purchase funds.

## Required before real deal payments

1. Complete the escrow contract's missing funding-payload correlation, funding/decision expiry and downstream Jetton failure recovery.
2. Deploy the reviewed 2-of-3 resolver and one immutable escrow per deal on TON testnet; verify the USDT master and derived escrow Jetton wallet independently.
3. Implement a backend worker that reconciles finalized TON traces and persists idempotent funding, payout and refund events with unique transaction/event constraints.
4. Prove successful payout, mutual refund, dispute freeze, replay rejection, recipient-wallet failure recovery and provider-outage behavior using independent testnet wallets and an independent indexer.
5. Obtain an independent contract/security audit and jurisdiction-specific legal/compliance approval.
6. Only then add the production deployment address and explicit audit approval, and enable checkout through a controlled release.

Never store seed phrases or private keys in Railway variables or the repository. Do not describe the marketplace as audited, insured or guaranteed unless independently verified.

## Other launch controls still needed

- KYC/AML and sanctions screening appropriate to each operating jurisdiction.
- Durable distributed API rate limiting and broader abuse controls.
- Managed image storage, upload moderation and operational retention policy.
- Automated backup/restore drills, monitoring, alerting and incident response.
- Independent security review and end-to-end acceptance across Telegram iOS, Android and web clients.
