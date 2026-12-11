"""Idempotent settlement ledger - foundation for the escrow reconciliation worker.

STATUS: tested foundation primitive, NOT yet wired into a production worker.
In production back this with a DB table having UNIQUE(tx_hash) and perform state
transitions via UPDATE ... WHERE state=:expected (compare-and-swap) in one txn.
Testnet-only: no network, no keys, no real payouts.
"""
from __future__ import annotations
import threading
from dataclasses import dataclass

@dataclass(frozen=True)
class LedgerResult:
    ok: bool
    code: str

def _r(code: str) -> LedgerResult:
    return LedgerResult(code == "OK", code)

class SettlementLedger:
    def __init__(self) -> None:
        self._seen_tx: set[str] = set()
        self._state: dict[str, str] = {}
        self._lock = threading.Lock()
    def set_state(self, deal_id: str, state: str) -> None:
        with self._lock: self._state[deal_id] = state
    def state(self, deal_id: str):
        with self._lock: return self._state.get(deal_id)
    def apply_settlement(self, *, tx_hash: str, deal_id: str,
                         expected_state: str, new_state: str) -> LedgerResult:
        if not tx_hash or not deal_id:
            return _r("BAD_INPUT")
        with self._lock:
            if tx_hash in self._seen_tx:
                return _r("REPLAY")
            if self._state.get(deal_id) != expected_state:
                return _r("BAD_STATE")
            self._seen_tx.add(tx_hash)
            self._state[deal_id] = new_state
        return _r("OK")
