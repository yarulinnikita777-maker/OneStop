import "@acton/env"
import "@acton/io"
import "@acton/emulation/network"
import "@acton/emulation/scripts"

import "../contracts/OneStopEscrow"
import "../contracts/storage"
import "../wrappers/OneStopEscrow.gen"
import "../vendor/acton-contracts/multisig-v2.1/contracts/messages"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/Multisig.gen"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/Order.gen"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/utils"

fun main() {
    val proposer = scripts.wallet("deployer");
    val multisigAddress: address? = env("MSIG_ADDRESS");
    val escrowAddress: address? = env("ESCROW_ADDRESS");
    val action: int = env("ESCROW_ACTION") ?? 1;
    val operationId: int = env("ESCROW_OPERATION_ID") ?? 1;
    val decisionNonce: int = env("ESCROW_DECISION_NONCE") ?? 1;
    val expirationDate: int = env("ESCROW_DECISION_EXPIRY") ?? (blockchain.now() + 600);
    val queryId: int = env("MSIG_QUERY_ID") ?? blockchain.now();

    if (multisigAddress == null || escrowAddress == null) {
        println("Set MSIG_ADDRESS and ESCROW_ADDRESS.");
        return;
    }
    assert (action == 1 || action == 2) throw 8030;
    assert (operationId > 0) throw 8031;
    assert (decisionNonce > 0) throw 8032;
    assert (expirationDate > blockchain.now()) throw 8033;

    val multisig = Multisig.fromAddress(multisigAddress);
    if (!scripts.isContractDeployed(multisig.address)) {
        println("Resolver is not deployed: {}", multisig.address);
        return;
    }
    val multisigData = multisig.getData();
    assert (multisigData.threshold == 2) throw 8034;
    assert (multisigData.nextOrderSeqno >= 0) throw 8035;

    val escrow = OneStopEscrow.fromAddress(escrowAddress);
    if (!scripts.isContractDeployed(escrow.address)) {
        println("Escrow is not deployed: {}", escrow.address);
        return;
    }
    val state = escrow.getEscrowState();
    assert (state.status == STATUS_DISPUTED) throw 8036;
    assert (state.resolverAddress == multisig.address) throw 8037;
    assert (decisionNonce > state.lastDecisionNonce) throw 8038;
    assert (operationId != state.lastSettlementQueryId) throw 8039;

    var recipient = state.sellerAddress;
    if (action == 2) {
        recipient = state.buyerAddress;
    }

    val decision = ResolverDecision {
        dealId: state.dealId,
        operationId: operationId as uint64,
        action: action as uint8,
        amount: state.expectedAmount,
        recipient,
        nonce: decisionNonce as uint64,
        expiresAt: expirationDate as uint32,
    };
    val decisionMessage = createMessage({
        bounce: true,
        dest: escrow.address,
        value: grams("0.1"),
        body: decision,
    });
    val actionMessage = SendMessageAction {
        mode: SEND_MODE_PAY_FEES_SEPARATELY as uint8,
        message: decisionMessage.messageCell,
    };
    var orderBody: DirectOrderActionsMap = [];
    orderBody.set(0, actionMessage.toCell());

    val orderSeqno = multisigData.nextOrderSeqno;
    val orderValueEstimate = multisig.getOrderEstimateForOrder(orderBody, expirationDate);
    val orderValue: int = env("MSIG_ORDER_VALUE") ?? (orderValueEstimate + grams("0.2"));
    assert (orderValue >= orderValueEstimate) throw 8040;

    val result = multisig.sendNewOrder(
        proposer.address,
        orderBody,
        expirationDate,
        false,
        0,
        orderSeqno as uint256,
        queryId as uint64,
        { value: orderValue, bounce: true },
    );
    if (result.waitForFirstTransaction() == null) {
        println("Resolver order proposal was not confirmed");
        return;
    }

    val orderAddress = multisig.getOrderAddress(orderSeqno as uint256);
    println("Resolver order proposed.");
    println("ORDER_SEQNO={}", orderSeqno);
    println("ORDER_ADDRESS={}", orderAddress);
    println("ESCROW_ADDRESS={}", escrow.address);
    println("Decision: {}", action == 1 ? "release to seller" : "refund to buyer");
    println("Two of three arbiters must approve before escrow execution.");
}
