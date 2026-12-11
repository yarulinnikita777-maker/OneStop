import unittest
from decimal import Decimal

from app.escrow_registry import validate_escrow_registration


class EscrowRegistrationValidationTests(unittest.TestCase):
    def setUp(self):
        self.master = "0:" + "1" * 64
        self.payload = {
            "network": "testnet",
            "contract_address": "0:" + "2" * 64,
            "jetton_master_address": self.master,
            "jetton_wallet_address": "0:" + "3" * 64,
            "buyer_address": "0:" + "4" * 64,
            "seller_address": "0:" + "5" * 64,
            "amount_atomic": 25_000_000,
            "funding_query_id": 9001,
            "funding_expires_at": 2_000_000_100,
            "contract_version": "0.4.0-funding-expiry-prototype",
        }

    def validate(self, payload=None, currency="USDT", amount=Decimal("25"), now=2_000_000_000):
        return validate_escrow_registration(
            deal_currency=currency,
            deal_amount=amount,
            payload=payload or self.payload,
            expected_jetton_master=self.master,
            now=now,
        )

    def test_accepts_valid_testnet_escrow_registration(self):
        result = self.validate()
        self.assertEqual(result["amount_atomic"], 25_000_000)
        self.assertEqual(result["funding_query_id"], 9001)
        self.assertEqual(result["network"], "testnet")

    def test_rejects_unconfigured_testnet_master(self):
        with self.assertRaisesRegex(ValueError, "master"):
            validate_escrow_registration(
                deal_currency="USDT",
                deal_amount=Decimal("25"),
                payload=self.payload,
                expected_jetton_master="",
                now=2_000_000_000,
            )

    def test_rejects_wrong_master_and_non_usdt_deal(self):
        with self.assertRaisesRegex(ValueError, "master"):
            self.validate(dict(self.payload, jetton_master_address="0:" + "9" * 64))
        with self.assertRaisesRegex(ValueError, "USDT"):
            self.validate(currency="TON")

    def test_rejects_amount_mismatch_and_non_atomic_amount(self):
        with self.assertRaisesRegex(ValueError, "amount"):
            self.validate(dict(self.payload, amount_atomic=24_999_999))
        with self.assertRaisesRegex(ValueError, "base units"):
            self.validate(amount=Decimal("0.0000001"))

    def test_rejects_expired_or_out_of_range_funding_deadline(self):
        with self.assertRaisesRegex(ValueError, "future"):
            self.validate(dict(self.payload, funding_expires_at=1_999_999_999))
        with self.assertRaisesRegex(ValueError, "uint32"):
            self.validate(dict(self.payload, funding_expires_at=2**32))

    def test_rejects_invalid_network_version_query_id_and_addresses(self):
        with self.assertRaisesRegex(ValueError, "testnet"):
            self.validate(dict(self.payload, network="mainnet"))
        with self.assertRaisesRegex(ValueError, "version"):
            self.validate(dict(self.payload, contract_version="0.3.0"))
        with self.assertRaisesRegex(ValueError, "query"):
            self.validate(dict(self.payload, funding_query_id=0))
        with self.assertRaisesRegex(ValueError, "address"):
            self.validate(dict(self.payload, buyer_address="not-an-address"))
        with self.assertRaisesRegex(ValueError, "different"):
            self.validate(dict(self.payload, seller_address=self.payload["buyer_address"]))


if __name__ == "__main__":
    unittest.main()
