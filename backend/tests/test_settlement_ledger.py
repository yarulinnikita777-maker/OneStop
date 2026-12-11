import threading, unittest
from concurrent.futures import ThreadPoolExecutor
from app.settlement_ledger import SettlementLedger

class SettlementLedgerTests(unittest.TestCase):
    def setUp(self):
        self.led=SettlementLedger(); self.led.set_state("D1","funded")
    def apply(self, tx="h1", deal="D1", expected="funded", new="payout_sent"):
        return self.led.apply_settlement(tx_hash=tx, deal_id=deal, expected_state=expected, new_state=new)
    def test_happy_path(self):
        self.assertEqual(self.apply().code,"OK"); self.assertEqual(self.led.state("D1"),"payout_sent")
    def test_replay_same_tx_rejected(self):
        self.assertEqual(self.apply().code,"OK"); self.led.set_state("D1","funded")
        self.assertEqual(self.apply().code,"REPLAY")
    def test_double_payout_rejected_via_state(self):
        self.assertEqual(self.apply().code,"OK"); self.assertEqual(self.apply(tx="h2").code,"BAD_STATE")
    def test_wrong_expected_state_rejected(self):
        self.assertEqual(self.apply(expected="released").code,"BAD_STATE")
    def test_buyer_refund_after_release_rejected(self):
        self.led.set_state("D1","released"); self.assertEqual(self.apply(new="refunded").code,"BAD_STATE")
    def test_bad_input(self):
        self.assertEqual(self.apply(tx="").code,"BAD_INPUT"); self.assertEqual(self.apply(deal="").code,"BAD_INPUT")
    def test_concurrent_same_tx_exactly_once(self):
        gate=threading.Event()
        def w(_): gate.wait(timeout=5); return self.apply(tx="hX").code
        with ThreadPoolExecutor(24) as ex:
            fs=[ex.submit(w,i) for i in range(24)]; gate.set(); codes=[f.result(timeout=10) for f in fs]
        self.assertEqual(codes.count("OK"),1); self.assertEqual(self.led.state("D1"),"payout_sent")
    def test_concurrent_different_tx_same_deal_exactly_once(self):
        gate=threading.Event()
        def w(i): gate.wait(timeout=5); return self.apply(tx=f"h{i}").code
        with ThreadPoolExecutor(24) as ex:
            fs=[ex.submit(w,i) for i in range(24)]; gate.set(); codes=[f.result(timeout=10) for f in fs]
        self.assertEqual(codes.count("OK"),1)

if __name__=="__main__": unittest.main()
