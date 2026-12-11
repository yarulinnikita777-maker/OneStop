import unittest

from app.ton_escrow_verifier import (
    find_matching_jetton_settlement,
    verify_finalized_settlement_trace,
    verify_escrow_settlement,
)


class JettonSettlementVerificationTests(unittest.TestCase):
    def setUp(self):
        self.master = "0:" + "1" * 64
        self.escrow_owner = "0:" + "2" * 64
        self.escrow_wallet = "0:" + "3" * 64
        self.recipient_owner = "0:" + "4" * 64
        self.recipient_wallet = "0:" + "5" * 64
        self.trace_id = "ab" * 32
        self.operation = {
            "operation": "transfer",
            "source": self.escrow_wallet,
            "destination": self.recipient_wallet,
            "jetton_master": self.master,
            "amount": "25000000",
            "query_id": 987654,
            "trace_id": self.trace_id,
            "tx_id": "cd" * 32,
        }

    def match(self, operation=None):
        return find_matching_jetton_settlement(
            [operation or self.operation],
            jetton_master=self.master,
            source_addresses={self.escrow_wallet, self.escrow_owner},
            destination_addresses={self.recipient_wallet, self.recipient_owner},
            amount=25_000_000,
            query_id=987654,
        )

    def test_matches_exact_recipient_side_transfer(self):
        self.assertIsNotNone(self.match())

    def test_rejects_wrong_master(self):
        op = dict(self.operation, jetton_master="0:" + "6" * 64)
        self.assertIsNone(self.match(op))

    def test_rejects_wrong_sender_or_destination(self):
        self.assertIsNone(self.match(dict(self.operation, source="0:" + "7" * 64)))
        self.assertIsNone(self.match(dict(self.operation, destination="0:" + "8" * 64)))

    def test_rejects_wrong_amount_or_query_id(self):
        self.assertIsNone(self.match(dict(self.operation, amount="24999999")))
        self.assertIsNone(self.match(dict(self.operation, query_id=987655)))

    def test_rejects_non_integer_amount_and_missing_trace_identifiers(self):
        self.assertIsNone(self.match(dict(self.operation, amount="25000000.5")))
        self.assertIsNone(self.match(dict(self.operation, trace_id="")))
        self.assertIsNone(self.match(dict(self.operation, tx_id="")))

    def test_rejects_duplicate_matching_query_id(self):
        self.assertIsNone(
            find_matching_jetton_settlement(
                [self.operation, dict(self.operation, tx_id="ef" * 32)],
                jetton_master=self.master,
                source_addresses={self.escrow_wallet},
                destination_addresses={self.recipient_wallet},
                amount=25_000_000,
                query_id=987654,
            )
        )

    def test_rejects_boolean_or_malformed_query_id(self):
        self.assertIsNone(self.match(dict(self.operation, query_id=True)))
        self.assertIsNone(self.match(dict(self.operation, query_id=False)))
        self.assertIsNone(self.match(dict(self.operation, query_id="987654x")))
        self.assertIsNone(self.match(dict(self.operation, query_id=0)))
        self.assertIsNone(self.match(dict(self.operation, query_id=-1)))

    def test_accepts_nested_master_address_shape(self):
        op = dict(self.operation, jetton_master=None, jetton={"address": self.master})
        self.assertIsNotNone(self.match(op))

    def trace(self):
        return {
            "trace_id": self.trace_id,
            "out_msgs": [{"msg_type": "int_msg", "hash": "aa" * 32, "destination": self.recipient_wallet}],
            "transaction": {
                "account": self.escrow_wallet,
                "success": True,
                "aborted": False,
                "emulated": False,
                "in_msg": {"bounced": False},
                "compute_phase": {"success": True},
                "action_phase": {"success": True},
            },
            "children": [
                {
                    "out_msgs": [],
                    "transaction": {
                        "account": self.recipient_wallet,
                        "success": True,
                        "aborted": False,
                        "emulated": False,
                        "in_msg": {"bounced": False, "hash": "aa" * 32},
                        "compute_phase": {"success": True},
                        "action_phase": {"success": True},
                    },
                    "children": [
                        {
                            "out_msgs": [],
                            "transaction": {
                                "account": self.recipient_owner,
                                "success": True,
                                "aborted": False,
                                "emulated": False,
                                "in_msg": {"bounced": False},
                                "compute_phase": {"success": True},
                                "action_phase": {"success": True},
                            },
                            "children": [],
                        }
                    ],
                }
            ],
        }

    def verify(self, trace=None):
        return verify_finalized_settlement_trace(
            trace or self.trace(),
            expected_trace_id=self.trace_id,
            required_accounts={self.escrow_wallet, self.recipient_wallet},
        )

    def test_accepts_completed_successful_trace_with_recipient_wallet(self):
        self.assertTrue(self.verify())

    def test_rejects_in_progress_trace_or_pending_internal_message(self):
        self.assertFalse(self.verify(trace=dict(self.trace(), in_progress=True)))
        trace = self.trace()
        trace["out_msgs"] = [{"msg_type": "int_msg"}]
        self.assertFalse(self.verify(trace=trace))

    def test_rejects_missing_trace_id(self):
        trace = self.trace()
        del trace["trace_id"]
        self.assertFalse(self.verify(trace=trace))

    def test_rejects_trace_id_mismatch_or_emulation(self):
        self.assertFalse(self.verify(trace=dict(self.trace(), trace_id="ef" * 32)))
        self.assertFalse(self.verify(trace=dict(self.trace(), emulated=True)))

    def test_rejects_failed_aborted_or_bounced_child_transaction(self):
        failed = self.trace()
        failed["children"][0]["transaction"]["success"] = False
        self.assertFalse(self.verify(trace=failed))

        aborted = self.trace()
        aborted["children"][0]["transaction"]["aborted"] = True
        self.assertFalse(self.verify(trace=aborted))

        bounced = self.trace()
        bounced["children"][0]["transaction"]["bounce_phase"] = {"type": "TrPhaseBounceOk"}
        self.assertFalse(self.verify(trace=bounced))

    def test_does_not_require_optional_owner_notification_transaction(self):
        trace = self.trace()
        trace["children"][0]["children"] = []
        self.assertTrue(self.verify(trace=trace))


    def test_ignores_failed_optional_recipient_owner_notification(self):
        trace = self.trace()
        trace["children"][0]["children"][0]["transaction"]["success"] = False
        self.assertTrue(self.verify(trace=trace))

    def test_rejects_missing_recipient_transaction_or_outgoing_message_data(self):
        trace = self.trace()
        trace["children"] = []
        self.assertFalse(self.verify(trace=trace))

        trace = self.trace()
        del trace["out_msgs"]
        self.assertFalse(self.verify(trace=trace))


    def verify_combined(self, operations=None, trace=None):
        return verify_escrow_settlement(
            trace or self.trace(),
            operations if operations is not None else [self.operation],
            expected_trace_id=self.trace_id,
            required_accounts={self.escrow_wallet, self.recipient_wallet},
            jetton_master=self.master,
            source_addresses={self.escrow_wallet, self.escrow_owner},
            destination_addresses={self.recipient_wallet, self.recipient_owner},
            amount=25_000_000,
            query_id=987654,
        )

    def test_combines_finalized_trace_and_exact_jetton_transfer(self):
        self.assertIsNotNone(self.verify_combined())

    def test_rejects_matching_transfer_from_another_trace(self):
        operation = dict(self.operation, trace_id="ef" * 32)
        self.assertIsNone(self.verify_combined([operation]))

    def test_rejects_duplicate_matching_transfers(self):
        duplicate = dict(self.operation, tx_id="ef" * 32)
        self.assertIsNone(self.verify_combined([self.operation, duplicate]))

    def test_rejects_exact_transfer_when_trace_is_not_finalized(self):
        trace = dict(self.trace(), in_progress=True)
        self.assertIsNone(self.verify_combined(trace=trace))

    def test_rejects_exact_transfer_when_token_or_recipient_is_wrong(self):
        wrong_master = dict(self.operation, jetton_master="0:" + "9" * 64)
        wrong_recipient = dict(self.operation, destination="0:" + "8" * 64)
        self.assertIsNone(self.verify_combined([wrong_master]))
        self.assertIsNone(self.verify_combined([wrong_recipient]))




    def test_accepts_internal_message_when_matching_child_transaction_is_present(self):
        trace = self.trace()
        message_hash = "11" * 32
        trace["out_msgs"] = [{"msg_type": "int_msg", "hash": message_hash, "destination": self.recipient_wallet}]
        trace["children"][0]["transaction"]["in_msg"]["hash"] = message_hash
        self.assertTrue(self.verify(trace=trace))

    def test_rejects_internal_message_when_child_transaction_hash_does_not_match(self):
        trace = self.trace()
        trace["out_msgs"] = [{"msg_type": "int_msg", "hash": "11" * 32, "destination": self.recipient_wallet}]
        trace["children"][0]["transaction"]["in_msg"]["hash"] = "22" * 32
        self.assertFalse(self.verify(trace=trace))


if __name__ == "__main__":
    unittest.main()
