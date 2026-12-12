import unittest

from app.ton_escrow_verifier import verify_recovery_recipient_transfer

MASTER = "0:" + "1" * 64
ESCROW_WALLET = "0:" + "2" * 64
BUYER_WALLET = "0:" + "3" * 64
OTHER_WALLET = "0:" + "4" * 64
ESCROW_OWNER = "0:" + "5" * 64
BUYER_OWNER = "0:" + "6" * 64
TRACE_ID = "ab" * 32
TX_HASH = "cd" * 32
MESSAGE_HASH = "ef" * 32


def transaction(account, *, tx_hash=None, in_hash=None):
    tx = {
        "account": account,
        "success": True,
        "aborted": False,
        "emulated": False,
        "in_msg": {"bounced": False, "hash": in_hash} if in_hash else {"bounced": False},
        "compute_phase": {"success": True},
        "action_phase": {"success": True},
    }
    if tx_hash:
        tx["hash"] = tx_hash
    return tx


def make_trace():
    return {
        "trace_id": TRACE_ID,
        "transaction": transaction(ESCROW_WALLET, tx_hash=TX_HASH),
        "out_msgs": [
            {
                "msg_type": "int_msg",
                "hash": MESSAGE_HASH,
                "destination": BUYER_WALLET,
            }
        ],
        "children": [
            {
                "transaction": transaction(BUYER_WALLET, in_hash=MESSAGE_HASH),
                "out_msgs": [],
                "children": [],
            }
        ],
    }


def make_operation(**changes):
    operation = {
        "operation": "transfer",
        "source": ESCROW_WALLET,
        "destination": BUYER_WALLET,
        "jetton_master": MASTER,
        "amount": "400000",
        "query_id": 9202,
        "trace_id": TRACE_ID,
        "tx_id": TX_HASH,
    }
    operation.update(changes)
    return operation


def verify(trace=None, operations=None, **changes):
    args = {
        "expected_trace_id": TRACE_ID,
        "jetton_master": MASTER,
        "escrow_jetton_wallet": ESCROW_WALLET,
        "escrow_owner": ESCROW_OWNER,
        "buyer_jetton_wallet": BUYER_WALLET,
        "buyer_owner": BUYER_OWNER,
        "amount": 400_000,
        "operation_id": 9202,
    }
    args.update(changes)
    return verify_recovery_recipient_transfer(
        trace or make_trace(),
        operations if operations is not None else [make_operation()],
        **args,
    )


class RecoveryRecipientVerificationTests(unittest.TestCase):
    def test_accepts_exact_finalized_transfer_to_buyer_wallet(self):
        self.assertIsNotNone(verify())

    def test_accepts_tonapi_owner_address_representation(self):
        self.assertIsNotNone(verify(operations=[make_operation(source=ESCROW_OWNER, destination=BUYER_OWNER)]))

    def test_rejects_wrong_recipient_wallet(self):
        self.assertIsNone(verify(operations=[make_operation(destination=OTHER_WALLET)]))

    def test_rejects_wrong_escrow_source_wallet(self):
        self.assertIsNone(verify(operations=[make_operation(source=OTHER_WALLET)]))

    def test_rejects_wrong_jetton_master(self):
        self.assertIsNone(verify(operations=[make_operation(jetton_master=OTHER_WALLET)]))

    def test_rejects_wrong_amount(self):
        self.assertIsNone(verify(operations=[make_operation(amount="399999")]))

    def test_rejects_wrong_operation_id(self):
        self.assertIsNone(verify(operations=[make_operation(query_id=9203)]))

    def test_rejects_duplicate_matching_recipient_transfers(self):
        duplicate = make_operation(tx_id="11" * 32)
        self.assertIsNone(verify(operations=[make_operation(), duplicate]))

    def test_rejects_missing_operation_transaction_hash(self):
        self.assertIsNone(verify(operations=[make_operation(tx_id="")]))

    def test_rejects_unfinalized_trace(self):
        self.assertIsNone(verify(trace=dict(make_trace(), in_progress=True)))

    def test_rejects_zero_amount_or_zero_operation_id(self):
        self.assertIsNone(verify(amount=0))
        self.assertIsNone(verify(operation_id=0))


if __name__ == "__main__":
    unittest.main()
