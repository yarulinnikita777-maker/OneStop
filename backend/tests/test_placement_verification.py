import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.main import apply_delivery_terms, placement_transfer_matches_invoice, telegram_reply_payload, ton_raw_address


class PlacementTransferVerificationTests(unittest.TestCase):
    def setUp(self):
        self.treasury = "0:" + "1" * 64
        self.master = "0:" + "2" * 64
        self.payer = "0:" + "3" * 64
        self.payer_jetton_wallet = "0:" + "4" * 64
        self.now = datetime.now(timezone.utc)
        self.invoice = SimpleNamespace(
            memo="ONESTOP-PLACE-42-ABCDEF",
            payer_address=self.payer,
            payer_jetton_wallet=self.payer_jetton_wallet,
            created_at=self.now - timedelta(minutes=2),
            expires_at=self.now + timedelta(minutes=28),
        )
        self.operation = {
            "operation": "transfer",
            "source": self.payer,
            "destination": self.treasury,
            "jetton": {"address": self.master},
            "amount": "25000000",
            "payload": {"comment": self.invoice.memo},
            "transaction_hash": "verified-transaction-hash",
            "utime": int(self.now.timestamp()),
        }

    def matches(self, operation=None):
        return placement_transfer_matches_invoice(
            operation if operation is not None else self.operation,
            self.invoice,
            self.treasury,
            self.master,
        )

    def test_accepts_canonical_tonapi_jetton_operation_without_optional_success_flag(self):
        self.assertTrue(self.matches())

    def test_accepts_expected_payer_jetton_wallet_as_source(self):
        operation = dict(self.operation, source=self.payer_jetton_wallet)
        self.assertTrue(self.matches(operation))

    def test_rejects_wrong_jetton_master(self):
        operation = dict(self.operation, jetton={"address": "0:" + "5" * 64})
        self.assertFalse(self.matches(operation))

    def test_rejects_wrong_destination(self):
        operation = dict(self.operation, destination="0:" + "6" * 64)
        self.assertFalse(self.matches(operation))

    def test_rejects_wrong_amount(self):
        operation = dict(self.operation, amount="24999999")
        self.assertFalse(self.matches(operation))

    def test_rejects_wrong_comment(self):
        operation = dict(self.operation, payload={"comment": "different invoice"})
        self.assertFalse(self.matches(operation))

    def test_rejects_unrelated_payer(self):
        operation = dict(self.operation, source="0:" + "7" * 64)
        self.assertFalse(self.matches(operation))

    def test_rejects_transfer_outside_invoice_window(self):
        operation = dict(self.operation, utime=int((self.now + timedelta(minutes=31)).timestamp()))
        self.assertFalse(self.matches(operation))

    def test_rejects_explicitly_failed_or_scam_marked_operations(self):
        self.assertFalse(self.matches(dict(self.operation, success=False)))
        self.assertFalse(self.matches(dict(self.operation, is_scam=True)))

    def test_rejects_missing_transaction_hash_or_malformed_timestamp(self):
        self.assertFalse(self.matches(dict(self.operation, transaction_hash="")))
        self.assertFalse(self.matches(dict(self.operation, utime="not-a-timestamp")))

    def test_ton_raw_address_accepts_raw_form(self):
        self.assertEqual(ton_raw_address(self.payer), self.payer)



class TelegramBotReplyTests(unittest.TestCase):
    def setUp(self):
        self.message = {"chat": {"id": 12345}, "text": "/start"}
        self.webapp = "https://onestop-auction-mini-app-production.up.railway.app"

    def test_start_returns_welcome_and_app_button(self):
        payload = telegram_reply_payload(self.message, self.webapp)
        self.assertIn("Welcome to OneStop Auction", payload["text"])
        self.assertEqual(payload["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"], self.webapp)

    def test_help_returns_command_list(self):
        payload = telegram_reply_payload(dict(self.message, text="/help"), self.webapp)
        self.assertIn("/auctions", payload["text"])

    def test_auctions_command_opens_marketplace(self):
        payload = telegram_reply_payload(dict(self.message, text="/auctions@OneStopAction_Bot"), self.webapp)
        self.assertEqual(payload["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"], self.webapp)

    def test_unknown_text_gets_a_helpful_reply(self):
        payload = telegram_reply_payload(dict(self.message, text="hello"), self.webapp)
        self.assertIn("/help", payload["text"])

    def test_message_without_chat_is_ignored(self):
        self.assertIsNone(telegram_reply_payload({"text": "/start"}, self.webapp))


class DeliveryTermsAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.buyer_id = 100
        self.seller_id = 200
        self.deal = SimpleNamespace(
            buyer_id=self.buyer_id,
            seller_id=self.seller_id,
            delivery_method="Courier",
            delivery_cost="10",
            delivery_notes="Old terms",
            delivery_accepted_buyer=1,
            delivery_accepted_seller=1,
            status="delivery_agreed",
            updated_at=None,
        )

    def test_buyer_edit_invalidates_sellers_old_acceptance(self):
        payload = SimpleNamespace(method="Pickup", cost="0", notes="New terms")
        apply_delivery_terms(self.deal, self.buyer_id, payload)
        self.assertEqual(self.deal.delivery_accepted_buyer, 1)
        self.assertEqual(self.deal.delivery_accepted_seller, 0)
        self.assertEqual(self.deal.status, "seller_confirmed")
        self.assertEqual(self.deal.delivery_method, "Pickup")

    def test_seller_edit_invalidates_buyers_old_acceptance(self):
        payload = SimpleNamespace(method="Courier", cost="15", notes="Revised terms")
        apply_delivery_terms(self.deal, self.seller_id, payload)
        self.assertEqual(self.deal.delivery_accepted_buyer, 0)
        self.assertEqual(self.deal.delivery_accepted_seller, 1)
        self.assertEqual(self.deal.status, "seller_confirmed")
        self.assertEqual(self.deal.delivery_cost, "15")


if __name__ == "__main__":
    unittest.main()
