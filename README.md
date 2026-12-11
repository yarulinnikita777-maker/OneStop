# OneStop Auction

Telegram-first auction marketplace with a responsive iOS/macOS-inspired Mini App, Telegram bot, FastAPI API and PostgreSQL.

## Live services

- Telegram bot: https://t.me/OneStopAction_Bot
- Mini App: https://onestop-auction-mini-app-production.up.railway.app
- API health: https://onestop-auction-api-production.up.railway.app/health
- API diagnostics: https://onestop-auction-api-production.up.railway.app/telegram/info
- Source: https://github.com/yarulinnikita777-maker/OneStop-auction

Production hosting is Railway. The deployed environment contains an API service and a Mini App service connected to PostgreSQL.

## Current functionality

- Telegram Mini App authentication using Telegram initData HMAC validation.
- Live auction catalogue, search and category filters.
- Create an auction with title, description, image URL, category, starting amount, currency (USDT, TON, BTC, ETH) and duration.
- Place bids with database row locking and seller Telegram notifications.
- Bounded anti-sniping: bids in the final 2 minutes extend the auction by 2 minutes, up to 5 extensions per lot.
- Saved lots, personal bid history and seller profile.
- Sellers can close their own active auctions.
- Expired auctions are marked ended when catalogue/detail data is read.
- English/Russian interface with language detection and manual toggle.
- TON Connect wallet connection UI and manifest.

## Listing categories and monetization

Standard categories remain free to publish: rentals, cars, auto parts, electronics, jobs, services, clothing, antiques and other goods.

Premium categories are displayed in a separate gold-accented rail above the standard categories:
- Business
- Real estate
- Land
- Company shares

The commercial model is a fixed **25 USDT placement fee per premium listing**, not a percentage or commission on the transaction. The fee applies to publication only; the auction price and any completed deal are not charged a platform percentage. The placement period matches the auction duration.

Premium listings are created as `pending_payment` and remain hidden until the API verifies the fee on TON. The Mini App now builds a TEP-74 USDT Jetton transfer through TON Connect with a unique per-listing memo. The API resolves and validates the payer's USDT Jetton wallet, checks the configured merchant wallet's Jetton transfer history through TONAPI, and only then publishes the listing. The verifier fails closed: wallet approval, a client callback, or a user-supplied transaction hash cannot publish a listing.

**Premium-placement checkout is enabled in production.** `TON_TREASURY_ADDRESS` is configured with the project's TON mainnet receiving wallet, and the API verifies placement transfers against TONAPI's on-chain Jetton history before publishing a listing. `TONAPI_TOKEN` is not configured yet, so requests use TonAPI's public unauthenticated endpoint with conservative rate limiting; add a token before scaling payment volume. The 25 USDT placement fee is a direct merchant payment, not escrow. Never share a seed phrase or private key; only the public receiving address is configured.


## Reputation, disputes and finance operations

- Public seller reputation is calculated only from reviews tied to deals whose buyer confirmed receipt. Auction detail views show the average rating, review count and completed-deal count.
- Participants can open a dispute during fulfilment and attach private JPG, PNG, WEBP or PDF evidence (up to 10 MB per file). Evidence downloads require Telegram authentication and deal participation; allowlisted admins can also access it.
- The Admin console provides a dispute queue, evidence access, moderation actions and a finance ledger. Configure ADMIN_TELEGRAM_IDS in Railway as a comma-separated list of numeric Telegram user IDs; without this allowlist, admin endpoints remain inaccessible.
- The ledger records verified premium-listing payments as settled placement revenue. If PLATFORM_COMMISSION_BPS is configured above zero, a deal commission is accrued only after receipt is confirmed (for example, 300 = 3%). Accrual is accounting-only: no buyer/seller funds are collected or moved by this setting.
- Admin dispute outcomes are restricted to non-funded deals. Any deal marked as funded is locked out of manual resolution until the audited escrow workflow exists.

## Important limitations — read before using real money

**Buyer-to-seller deal payments, escrow, settlement and refunds are not implemented.** The only live crypto payment is the fixed 25 USDT fee for publishing a paid-placement listing. TON Connect builds and submits that USDT Jetton transfer, and the API verifies it server-side before publication. This does not protect or settle the auction purchase itself. Deal records start with `payment_status=not_started`; seller shipment is blocked until a future on-chain escrow verifier marks funding as `funded`. Do not send cryptocurrency to sellers or operators for an auction purchase.

The first planned rail is USDT Jetton on TON using a non-custodial escrow contract. Mainnet release requires a deployed and independently audited contract, a trusted TON transaction verifier, release/refund/dispute flows, testnet acceptance tests, and jurisdiction-specific legal/operational review. See [TON USDT escrow release gate](docs/TON_USDT_ESCROW_RELEASE_GATE.md).

Other launch blockers:
- Product images are currently supplied as HTTPS image URLs; direct image upload and managed object storage are not implemented.
- Admin moderation and dispute review are available when ADMIN_TELEGRAM_IDS is configured as a comma-separated allowlist of Telegram numeric user IDs. Evidence is stored privately and can only be downloaded by deal participants or allowlisted admins.
- KYC/AML and sanctions screening are not implemented; complete a jurisdiction-specific compliance review before opening the marketplace broadly.
- No independent smart-contract audit or buyer/seller escrow payment verification.
- No durable distributed rate limiting or anti-sniping policy.
- Catalogue currently starts empty until sellers publish real listings.

Keep the product in test/pilot mode until the payment, moderation, compliance and operational controls are complete.

## Local development

1. Copy `.env.example` to `.env` and configure the required secrets.
2. Run `docker compose up --build`.
3. Open the Mini App at http://localhost:5173 and API docs at http://localhost:8000/docs.

Never commit bot tokens, database credentials, webhook secrets or wallet keys. Configure production secrets in Railway Variables.
