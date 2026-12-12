import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.responses import JSONResponse

from app import main


MASTER = "0:" + "1" * 64
ESCROW_WALLET = "0:" + "2" * 64
BUYER_WALLET = "0:" + "3" * 64
ESCROW_OWNER = "0:" + "4" * 64
BUYER_OWNER = "0:" + "5" * 64
TRACE_ID = "ab" * 32
TX_HASH = "cd" * 32
MESSAGE_HASH = "ef" * 32


def transaction(account, *, tx_hash=None, in_hash=None):
    value = {
        "account": account,
        "success": True,
        "aborted": False,
        "emulated": False,
        "in_msg": {"bounced": False, "hash": in_hash} if in_hash else {"bounced": False},
        "compute_phase": {"success": True},
        "action_phase": {"success": True},
    }
    if tx_hash:
        value["hash"] = tx_hash
    return value


def finalized_trace():
    return {
        "trace_id": TRACE_ID,
        "transaction": transaction(ESCROW_WALLET, tx_hash=TX_HASH),
        "out_msgs": [
            {"msg_type": "int_msg", "hash": MESSAGE_HASH, "destination": BUYER_WALLET}
        ],
        "children": [
            {
                "transaction": transaction(BUYER_WALLET, in_hash=MESSAGE_HASH),
                "out_msgs": [],
                "children": [],
            }
        ],
    }


def matching_operation():
    return {
        "operation": "transfer",
        "source": ESCROW_WALLET,
        "destination": BUYER_WALLET,
        "jetton_master": MASTER,
        "amount": "400000",
        "query_id": 9202,
        "trace_id": TRACE_ID,
        "tx_id": TX_HASH,
    }


class FakeSession:
    def __init__(self, row):
        self.row = row
        self.events = []
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def execute(self, _statement):
        return SimpleNamespace(scalar_one_or_none=lambda: self.row)

    def add(self, event):
        self.events.append(event)

    async def commit(self):
        self.committed = True


class RecoveryEndpointTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.row = SimpleNamespace(
            deal_id=77,
            network="testnet",
            contract_address=ESCROW_OWNER,
            jetton_master_address=MASTER,
            jetton_wallet_address=ESCROW_WALLET,
            buyer_address=BUYER_OWNER,
            seller_address="0:" + "6" * 64,
        )
        self.session = FakeSession(self.row)
        self.payload = main.RecoveryVerificationRequest(
            trace_id=TRACE_ID,
            operation_id=9202,
            amount_atomic=400000,
            nonce=17,
            expires_at=int(time.time()) + 600,
        )
        self.patches = [
            patch.object(main, "Session", return_value=self.session),
            patch.object(main, "telegram_user", return_value=1234),
            patch.object(main, "require_admin", return_value=None),
            patch.dict(os.environ, {"TON_ESCROW_TESTNET_USDT_MASTER_ADDRESS": MASTER}),
            patch.object(
                main,
                "tonapi_get_method",
                new=AsyncMock(side_effect=self.get_wallet_address),
            ),
            patch.object(
                main,
                "tonapi_get",
                new=AsyncMock(side_effect=self.get_tonapi_resource),
            ),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.trace = finalized_trace()
        self.operations = [matching_operation()]

    async def get_wallet_address(self, _master, _method, args):
        owner = args[0]
        wallet = ESCROW_WALLET if owner == ESCROW_OWNER else BUYER_WALLET
        return {"decoded": {"jetton_wallet_address": wallet}}

    async def get_tonapi_resource(self, url, _params=None):
        if "/v2/traces/" in url:
            return self.trace
        if "/jettons/history" in url:
            return {"operations": self.operations}
        raise AssertionError(f"Unexpected TONAPI URL: {url}")

    async def test_returns_unsigned_confirmation_only_after_exact_finalized_transfer(self):
        result = await main.verify_deal_escrow_recovery(
            77, self.payload, x_telegram_init_data="admin-init-data"
        )

        self.assertTrue(result["verified"])
        self.assertEqual(result["status"], "recipient_transfer_finalized")
        self.assertEqual(result["confirm_recovery"]["operation_id"], 9202)
        self.assertEqual(result["confirm_recovery"]["nonce"], 17)
        self.assertFalse(result["payment_enabled"])
        self.assertIn("unsigned payload only", result["submission"])
        self.assertEqual(len(self.session.events), 1)
        self.assertEqual(
            self.session.events[0].event_type,
            "escrow_recovery_recipient_verified",
        )
        self.assertTrue(self.session.committed)

    async def test_returns_pending_without_confirm_payload_when_transfer_is_not_proven(self):
        self.operations = [dict(matching_operation(), destination="0:" + "7" * 64)]

        result = await main.verify_deal_escrow_recovery(
            77, self.payload, x_telegram_init_data="admin-init-data"
        )

        self.assertIsInstance(result, JSONResponse)
        self.assertEqual(result.status_code, 202)
        self.assertEqual(len(self.session.events), 0)
        self.assertFalse(self.session.committed)

    async def test_rejects_non_testnet_registration_before_tonapi_calls(self):
        self.row.network = "mainnet"

        with self.assertRaises(main.HTTPException) as raised:
            await main.verify_deal_escrow_recovery(
                77, self.payload, x_telegram_init_data="admin-init-data"
            )

        self.assertEqual(raised.exception.status_code, 409)
        main.tonapi_get.assert_not_awaited()

    async def test_rejects_unconfigured_jetton_master(self):
        self.row.jetton_master_address = "0:" + "8" * 64

        with self.assertRaises(main.HTTPException) as raised:
            await main.verify_deal_escrow_recovery(
                77, self.payload, x_telegram_init_data="admin-init-data"
            )

        self.assertEqual(raised.exception.status_code, 409)
        main.tonapi_get.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
