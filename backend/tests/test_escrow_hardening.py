import unittest
from app.ton_escrow_verifier import (
    find_matching_jetton_settlement, verify_escrow_settlement,
    verify_finalized_settlement_trace,
)
from app.escrow_registry import validate_escrow_registration
from decimal import Decimal

MASTER = "0:" + "1" * 64
SRC = "0:" + "3" * 64
DST = "0:" + "5" * 64
TRACE = "ab" * 32

def op(**kw):
    base = dict(operation="transfer", source=SRC, destination=DST,
                jetton_master=MASTER, amount="25000000", query_id=987654,
                trace_id=TRACE, tx_id="cd" * 32)
    base.update(kw); return base

def match(operations):
    return find_matching_jetton_settlement(
        operations, jetton_master=MASTER, source_addresses={SRC},
        destination_addresses={DST}, amount=25_000_000, query_id=987654)

def tx(account, **kw):
    base = dict(account=account, success=True, aborted=False, emulated=False,
                in_msg={"bounced": False}, compute_phase={"success": True},
                action_phase={"success": True})
    base.update(kw); return base

def trace(child_hashes=None, root_hash=None):
    child = {"out_msgs": [], "transaction": tx(DST, in_msg={"bounced": False, "hash": "aa" * 32}), "children": []}
    if child_hashes:
        child["transaction"]["hash"] = child_hashes
    root_tx = tx(SRC)
    if root_hash:
        root_tx["hash"] = root_hash
    return {"trace_id": TRACE,
            "out_msgs": [{"msg_type": "int_msg", "hash": "aa" * 32, "destination": DST}],
            "transaction": root_tx, "children": [child]}

class NormalizationTests(unittest.TestCase):
    def test_uppercase_raw_source_matches(self):
        self.assertIsNotNone(match([op(source="0:" + "3" * 64, destination="0:" + "5" * 64)]))
    def test_wrong_master_still_rejected(self):
        self.assertIsNone(match([op(jetton_master="0:" + "6" * 64)]))

class TxLinkageTests(unittest.TestCase):
    def verify(self, operations, tr):
        return verify_escrow_settlement(
            tr, operations, expected_trace_id=TRACE,
            required_accounts={SRC, DST}, jetton_master=MASTER,
            source_addresses={SRC}, destination_addresses={DST},
            amount=25_000_000, query_id=987654)
    def test_no_hashes_legacy_accepts(self):
        self.assertIsNotNone(self.verify([op()], trace()))
    def test_tx_in_trace_accepted(self):
        self.assertIsNotNone(self.verify([op(tx_id="cd" * 32)], trace(child_hashes="cd" * 32)))
    def test_tx_not_in_trace_rejected(self):
        self.assertIsNone(self.verify([op(tx_id="ef" * 32)], trace(child_hashes="cd" * 32)))

class DepthGuardTests(unittest.TestCase):
    def test_deep_trace_rejected_without_crash(self):
        node = {"out_msgs": [], "transaction": tx(DST), "children": []}
        for _ in range(200):
            node = {"out_msgs": [], "transaction": tx(SRC), "children": [node]}
        node["trace_id"] = TRACE
        self.assertFalse(verify_finalized_settlement_trace(
            node, expected_trace_id=TRACE, required_accounts={SRC, DST}))

class WideTraceGuardTests(unittest.TestCase):
    def test_wide_trace_rejected_when_account_scan_budget_exceeded(self):
        other = "0:" + "7" * 64
        children = [
            {"transaction": tx(other), "children": []}
            for _ in range(10000)
        ]
        children.append({"transaction": tx(DST), "children": []})
        wide = {
            "trace_id": TRACE,
            "transaction": tx(SRC),
            "out_msgs": [],
            "children": children,
        }
        self.assertFalse(verify_finalized_settlement_trace(
            wide, expected_trace_id=TRACE, required_accounts={SRC, DST}))


class RegistryHardeningTests(unittest.TestCase):
    def payload(self, **kw):
        base = dict(network="testnet", contract_address="0:" + "2" * 64,
                    jetton_master_address=MASTER, jetton_wallet_address="0:" + "3" * 64,
                    buyer_address="0:" + "4" * 64, seller_address="0:" + "5" * 64,
                    amount_atomic=25_000_000, funding_query_id=9001,
                    funding_expires_at=2_000_000_100,
                    contract_version="0.4.0-funding-expiry-prototype")
        base.update(kw); return base
    def validate(self, p, **kw):
        return validate_escrow_registration(deal_currency="USDT", deal_amount=Decimal("25"),
                                            payload=p, expected_jetton_master=MASTER,
                                            now=2_000_000_000, **kw)
    def test_valid_still_passes(self):
        self.assertEqual(self.validate(self.payload())["amount_atomic"], 25_000_000)
    def test_workchain_7_rejected(self):
        with self.assertRaisesRegex(ValueError, "address"):
            self.validate(self.payload(buyer_address="7:" + "4" * 64))
    def test_wallet_equals_buyer_rejected(self):
        with self.assertRaisesRegex(ValueError, "differ"):
            self.validate(self.payload(jetton_wallet_address="0:" + "4" * 64))
    def test_participant_binding_mismatch(self):
        with self.assertRaisesRegex(ValueError, "participant"):
            self.validate(self.payload(), expected_buyer="0:" + "9" * 64)
    def test_participant_binding_match(self):
        r = self.validate(self.payload(), expected_buyer="0:" + "4" * 64, expected_seller="0:" + "5" * 64)
        self.assertEqual(r["buyer_address"], "0:" + "4" * 64)

if __name__ == "__main__":
    unittest.main()
