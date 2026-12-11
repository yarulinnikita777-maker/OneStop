import "@acton/env"
import "@acton/io"
import "@acton/emulation/network"
import "@acton/emulation/scripts"

import "../vendor/acton-contracts/multisig-v2.1/wrappers/Multisig.gen"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/Order.gen"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/utils"

fun main() {
    val multisigAddress: address? = env("MSIG_ADDRESS");
    val orderSeqno: int? = env("MSIG_ORDER_SEQNO");
    val signerIndex: int = env("MSIG_SIGNER_INDEX") ?? -1;
    val queryId: int = env("MSIG_APPROVAL_QUERY_ID") ?? blockchain.now();

    if (multisigAddress == null || orderSeqno == null) {
        println("Set MSIG_ADDRESS and MSIG_ORDER_SEQNO.");
        return;
    }
    assert (signerIndex >= 0 && signerIndex <= 2) throw 8050;

    var signer = scripts.wallet("arbiter-1");
    if (signerIndex == 1) {
        signer = scripts.wallet("arbiter-2");
    } else if (signerIndex == 2) {
        signer = scripts.wallet("arbiter-3");
    }

    val multisig = Multisig.fromAddress(multisigAddress);
    if (!scripts.isContractDeployed(multisig.address)) {
        println("Resolver is not deployed: {}", multisig.address);
        return;
    }
    val multisigData = multisig.getData();
    assert (multisigData.threshold == 2) throw 8051;

    val order = Order.fromAddress(multisig.getOrderAddress(orderSeqno as uint256));
    if (!scripts.isContractDeployed(order.address)) {
        println("Resolver order is not deployed: {}", order.address);
        return;
    }

    val result = order.sendApprove(
        signer.address,
        signerIndex,
        queryId as uint64,
        { value: grams("0.1"), bounce: true },
    );
    if (result.waitForFirstTransaction() == null) {
        println("Approval transaction was not confirmed");
        return;
    }

    val orderData = order.getData();
    println("Approval submitted by signer {} ({})", signerIndex, signer.address);
    println("ORDER_ADDRESS={}", order.address);
    println("Approvals recorded: {}", orderData.approvalsNum);
    println("Order sent for execution: {}", orderData.sentForExecution);
    println("The second distinct approval triggers the escrow decision.");
}
