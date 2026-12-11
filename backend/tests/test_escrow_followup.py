import unittest
from decimal import Decimal

from app.ton_escrow_verifier import verify_escrow_settlement, verify_finalized_settlement_trace
from app.escrow_registry import validate_escrow_registration

MASTER = "0:" + "1" * 64
SRC = "0:" + "3" * 64
DST = "0:" + "5" * 64
TRACE = "ab" * 32
TX_HASH = "cd" * 32


def transaction(account, **extra):
    value = {
        "account": account, "success": True, "aborted": False,
        "emulated": False, "in_msg": {"bounced": False},
        "compute_phase": {"success": True}, "action_phase": {"success": True},
    }
    value.update(extra)
    return value


def settlement_trace(with_hash=False):
    child_tx = transaction(DST, in_msg={"bounced": False, "hash": "aa" * 32})
    root_tx = transaction(SRC)
    if with_hash:
        root_tx["hash"] = TX_HASH
        child_tx["hash"] = "ee" * 32
    return {
        "trace_id": TRACE,
        "transaction": root_tx,
        "out_msgs": [{"msg_type": "int_msg", "hash": "aa" * 32, "destination": DST}],
        "children": [{"transaction": child_tx, "out_msgs": [], "children": []}],
    }


def operation(tx_id=TX_HASH):
    return {
        "operation": "transfer", "source": SRC, "destination": DST,
        "jetton_master": MASTER, "amount": "25000000", "query_id": 987654,
        "trace_id": TRACE, "tx_id": tx_id,
    }


def verify(trace, require_tx_hashes=False, op=None):
    return verify_escrow_settlement(
        trace, [op or operation()], expected_trace_id=TRACE,
        required_accounts={SRC, DST}, jetton_master=MASTER,
        source_addresses={SRC}, destination_addresses={DST},
        amount=25_000_000, query_id=987654,
        require_tx_hashes=require_tx_hashes,
    )


class StrictHashModeTests(unittest.TestCase):
    def test_legacy_mode_accepts_trace_without_transaction_hashes(self):
        self.assertIsNotNone(verify(settlement_trace(), require_tx_hashes=False))

    def test_strict_mode_rejects_trace_without_transaction_hashes(self):
        self.assertIsNone(verify(settlement_trace(), require_tx_hashes=True))

    def test_strict_mode_accepts_matching_transaction_hash(self):
        self.assertIsNotNone(verify(settlement_trace(with_hash=True), require_tx_hashes=True))

    def test_strict_mode_rejects_operation_hash_not_present_in_trace(self):
        self.assertIsNone(verify(
            settlement_trace(with_hash=True), require_tx_hashes=True,
            op=operation(tx_id="ef" * 32),
        ))


class WideTreeGuardTests(unittest.TestCase):
    def test_wide_trace_with_required_account_beyond_scan_budget_is_rejected(self):
        unrelated = "0:" + "7" * 64
        children = [
            {"transaction": transaction(unrelated), "out_msgs": [], "children": []}
            for _ in range(10001)
        ]
        children.append({"transaction": transaction(DST), "out_msgs": [], "children": []})
        trace = {
            "trace_id": TRACE, "transaction": transaction(SRC),
            "out_msgs": [], "children": children,
        }
        self.assertFalse(verify_finalized_settlement_trace(
            trace, expected_trace_id=TRACE, required_accounts={SRC, DST},
        ))


class RegistryPairwiseDistinctTests(unittest.TestCase):
    def payload(self, **changes):
        value = {
            "network": "testnet", "contract_address": "0:" + "2" * 64,
            "jetton_master_address": MASTER, "jetton_wallet_address": "0:" + "3" * 64,
            "buyer_address": "0:" + "4" * 64, "seller_address": "0:" + "5" * 64,
            "amount_atomic": 25_000_000, "funding_query_id": 9001,
            "funding_expires_at": 2_000_000_100,
            "contract_version": "0.4.0-funding-expiry-prototype",
        }
        value.update(changes)
        return value

    def validate(self, payload):
        return validate_escrow_registration(
            deal_currency="USDT", deal_amount=Decimal("25"), payload=payload,
            expected_jetton_master=MASTER, now=2_000_000_000,
        )

    def test_contract_and_master_must_be_distinct(self):
        with self.assertRaisesRegex(ValueError, "pairwise distinct"):
            self.validate(self.payload(contract_address=MASTER))

    def test_buyer_and_master_must_be_distinct(self):
        with self.assertRaisesRegex(ValueError, "pairwise distinct"):
            self.validate(self.payload(buyer_address=MASTER))

    def test_seller_and_contract_must_be_distinct(self):
        with self.assertRaisesRegex(ValueError, "pairwise distinct"):
            self.validate(self.payload(seller_address="0:" + "2" * 64))


if __name__ == "__main__":
    unittest.main()
