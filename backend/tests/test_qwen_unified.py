import unittest
from app.ton_escrow_verifier import verify_finalized_settlement_trace, verify_escrow_settlement

MASTER="0:"+"1"*64; SRC="0:"+"3"*64; DST="0:"+"5"*64; OTHER="0:"+"7"*64; TRACE="ab"*32

def tx(account, **extra):
    v={"account":account,"success":True,"aborted":False,"emulated":False,
       "in_msg":{"bounced":False},"compute_phase":{"success":True},"action_phase":{"success":True}}
    v.update(extra); return v

class BudgetFailClosedTests(unittest.TestCase):
    def test_budget_exhaustion_rejects_even_if_required_account_found_early(self):
        children=[{"transaction":tx(DST,in_msg={"bounced":False,"hash":"aa"*32}),"out_msgs":[],"children":[]}]
        children+=[{"transaction":tx(OTHER),"out_msgs":[],"children":[]} for _ in range(10001)]
        trace={"trace_id":TRACE,"transaction":tx(SRC),
               "out_msgs":[{"msg_type":"int_msg","hash":"aa"*32,"destination":DST}],"children":children}
        self.assertFalse(verify_finalized_settlement_trace(trace,expected_trace_id=TRACE,required_accounts={SRC,DST}))
    def test_small_valid_trace_still_accepted(self):
        trace={"trace_id":TRACE,"transaction":tx(SRC),
               "out_msgs":[{"msg_type":"int_msg","hash":"aa"*32,"destination":DST}],
               "children":[{"transaction":tx(DST,in_msg={"bounced":False,"hash":"aa"*32}),"out_msgs":[],"children":[]}]}
        self.assertTrue(verify_finalized_settlement_trace(trace,expected_trace_id=TRACE,required_accounts={SRC,DST}))

class StrictHashEdgeTests(unittest.TestCase):
    def _trace(self, with_hash):
        root=tx(SRC); child=tx(DST,in_msg={"bounced":False,"hash":"aa"*32})
        if with_hash: root["hash"]="cd"*32; child["hash"]="ee"*32
        return {"trace_id":TRACE,"transaction":root,
                "out_msgs":[{"msg_type":"int_msg","hash":"aa"*32,"destination":DST}],
                "children":[{"transaction":child,"out_msgs":[],"children":[]}]}
    def _op(self, tx_id="cd"*32):
        return {"operation":"transfer","source":SRC,"destination":DST,"jetton_master":MASTER,
                "amount":"25000000","query_id":987654,"trace_id":TRACE,"tx_id":tx_id}
    def _verify(self, trace, op, strict):
        return verify_escrow_settlement(trace,[op],expected_trace_id=TRACE,required_accounts={SRC,DST},
            jetton_master=MASTER,source_addresses={SRC},destination_addresses={DST},
            amount=25_000_000,query_id=987654,require_tx_hashes=strict)
    def test_strict_rejects_hashless_trace(self):
        self.assertIsNone(self._verify(self._trace(False),self._op(),True))
    def test_strict_accepts_linked_hash(self):
        self.assertIsNotNone(self._verify(self._trace(True),self._op(),True))
    def test_strict_rejects_unlinked_hash(self):
        self.assertIsNone(self._verify(self._trace(True),self._op(tx_id="ef"*32),True))

if __name__=="__main__": unittest.main()
