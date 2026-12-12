# OneStop Auction — delivery status

## Upstream reuse review

- Source-level evaluation of external auction and escrow implementations: [UPSTREAM_REUSE_REVIEW.md](UPSTREAM_REUSE_REVIEW.md). The review records why Webdom cannot currently be copied (no declared license) and why ENACT is a reference, not a drop-in auction escrow. Official TON Jetton and Multisig references remain pinned and tested.

## Deployed product

- Telegram bot, webhook, /start, /auctions, /help, /myid, Mini App launch button and menu button.
- FastAPI API, PostgreSQL persistence and Telegram Mini App HMAC authentication.
- Auction catalogue, search/category filters, listing creation, details, bidding, saved lots and seller profile/history.
- PostgreSQL row locking for bid writes, per-user bid rate limit and bounded anti-sniping.
- Background auction-expiry worker; expired auctions create a deal for the highest valid bid and notify buyer/seller.
- Seller-only auction closing and buyer/seller deal workflow for delivery terms, tracking, messages, reviews and disputes.
- Admin moderation, private evidence access and finance ledger, gated by the ADMIN_TELEGRAM_IDS allowlist.
- RU/EN responsive Mini App and TON Connect wallet connection.
- Fixed 25 USDT premium-listing fee on TON, verified server-side against TONAPI Jetton history before publication.

## Financial boundary — important

The 25 USDT premium-listing fee is a direct merchant payment. It is not buyer-to-seller escrow.

Buyer-to-seller deal payments, escrow funding, seller payouts and refunds are not enabled. The API deliberately reports /api/payments/config as disabled, and shipping/receipt/cancellation guards do not treat wallet connection or client-provided transaction data as proof of funding. The Tolk escrow is a prototype only; no production escrow/resolver is deployed or independently audited. Never accept auction purchase funds outside a verified future escrow flow.

## Remaining work before public real-money launch

1. Escrow contract completion: add funding payload deal-ID/nonce validation, expiry, and robust downstream Jetton failure/recovery handling.
2. Testnet deployment: deploy the pinned 2-of-3 resolver and per-deal escrow instances; verify master/wallet derivation and test with independent wallets.
3. Settlement backend: connect TONAPI trace reconciliation to deal records, persist idempotent funding/payout/refund events and run a monitored background worker.
4. End-to-end acceptance: prove funding, release, mutual refund, dispute freeze, replay rejection, provider outage and recipient-wallet failure recovery.
5. Independent audit and legal review: audit contracts and backend; complete jurisdiction-specific licensing, KYC/AML, sanctions and consumer-protection review.
6. Operations: durable distributed rate limiting, backups/restore drills, monitoring, alerting and incident response.
7. Media: managed object storage, upload validation, image moderation and retention controls.

## Release rule

Do not enable buyer-to-seller real-money checkout until every escrow, verifier, testnet, audit and compliance gate above is closed. Never represent a queued Jetton transfer as a completed payout or refund.
