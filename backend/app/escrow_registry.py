"""Validation for manually registering a per-deal TON Testnet escrow.

Registration is intentionally separate from payment enablement: records remain
unverified until an independent on-chain reconciliation worker is connected.
"""
from decimal import Decimal, InvalidOperation
import re
from typing import Any

ESCROW_CONTRACT_VERSION = "0.4.0-funding-expiry-prototype"
_RAW_TON_ADDRESS = re.compile(r"^(?:-1|0):[0-9a-f]{64}$")


def validate_escrow_registration(
    *,
    deal_currency: str,
    deal_amount: Decimal | str | int,
    payload: dict[str, Any],
    expected_jetton_master: str,
    now: int,
    expected_buyer: str | None = None,
    expected_seller: str | None = None,
) -> dict[str, Any]:
    if not isinstance(expected_jetton_master, str) or not _RAW_TON_ADDRESS.fullmatch(expected_jetton_master):
        raise ValueError("Configured testnet USDT master address is missing or invalid")
    if str(deal_currency).upper() != "USDT":
        raise ValueError("Escrow registry currently supports USDT deals only")
    if payload.get("network") != "testnet":
        raise ValueError("Only TON testnet escrow registration is allowed")
    if payload.get("contract_version") != ESCROW_CONTRACT_VERSION:
        raise ValueError("Escrow contract version does not match the reviewed testnet build")

    address_fields = (
        "contract_address",
        "jetton_master_address",
        "jetton_wallet_address",
        "buyer_address",
        "seller_address",
    )
    normalized: dict[str, Any] = {}
    for field in address_fields:
        value = payload.get(field)
        if not isinstance(value, str) or not _RAW_TON_ADDRESS.fullmatch(value):
            raise ValueError(f"Invalid raw TON address: {field}")
        normalized[field] = value

    if normalized["jetton_master_address"] != expected_jetton_master:
        raise ValueError("Jetton master does not match the configured testnet USDT master")
    if normalized["buyer_address"] == normalized["seller_address"]:
        raise ValueError("Buyer and seller wallet addresses must be different")
    wallet = normalized["jetton_wallet_address"]
    for other in ("contract_address", "buyer_address", "seller_address", "jetton_master_address"):
        if wallet == normalized[other]:
            raise ValueError(f"Jetton wallet address must differ from {other}")
    addr_values = [normalized[field] for field in address_fields]
    if len(set(addr_values)) != len(addr_values):
        raise ValueError("Escrow addresses must be pairwise distinct")
    if expected_buyer is not None and normalized["buyer_address"] != expected_buyer:
        raise ValueError("Buyer address does not match the deal participant")
    if expected_seller is not None and normalized["seller_address"] != expected_seller:
        raise ValueError("Seller address does not match the deal participant")

    try:
        deal_value = Decimal(str(deal_amount))
    except (InvalidOperation, ValueError):
        raise ValueError("Deal amount is invalid") from None
    if not deal_value.is_finite() or deal_value <= 0:
        raise ValueError("Deal amount must be positive and finite")
    atomic = deal_value * Decimal(1_000_000)
    if atomic != atomic.to_integral_value():
        raise ValueError("Deal amount cannot be represented exactly in USDT base units")
    expected_atomic = int(atomic)

    amount_atomic = payload.get("amount_atomic")
    if type(amount_atomic) is not int or amount_atomic != expected_atomic:
        raise ValueError("Escrow amount does not match the deal amount in USDT base units")

    funding_query_id = payload.get("funding_query_id")
    if type(funding_query_id) is not int or not 0 < funding_query_id < 2**64:
        raise ValueError("Funding query ID must be a non-zero uint64")

    funding_expires_at = payload.get("funding_expires_at")
    if type(funding_expires_at) is not int or not now < funding_expires_at < 2**32:
        raise ValueError("Funding expiry must be a future uint32 Unix timestamp")

    normalized.update({
        "network": "testnet",
        "amount_atomic": expected_atomic,
        "funding_query_id": funding_query_id,
        "funding_expires_at": funding_expires_at,
        "contract_version": ESCROW_CONTRACT_VERSION,
    })
    return normalized
