import "@acton/build"
import "@acton/emulation/network"
import "@acton/emulation/testing"
import "@acton/testing/expect"

import "../contracts/OneStopEscrow"
import "../contracts/storage"
import "../wrappers/OneStopEscrow.gen"
import "../vendor/acton-contracts/multisig-v2.1/contracts/messages"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/Multisig.gen"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/Order.gen"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/utils"

get fun `test real 2-of-3 multisig order authorizes escrow release`() {
    testing.registerLibrary(build("Order"));

    val deployer = testing.treasury("integration-deployer");
    val proposer = testing.treasury("integration-proposer");
    val signer0 = testing.treasury("integration-signer-0");
    val signer1 = testing.treasury("integration-signer-1");
    val signer2 = testing.treasury("integration-signer-2");
    val buyer = testing.treasury("integration-buyer");
    val seller = testing.treasury("integration-seller");
    val jettonWallet = testing.treasury("integration-escrow-jetton-wallet");

    var signers = array<address> [];
    signers.push(signer0.address);
    signers.push(signer1.address);
    signers.push(signer2.address);
    var proposers = array<address> [];
    proposers.push(proposer.address);

    val multisig = Multisig.fromConfig(2, signers, proposers, false);
    val deployMultisig = multisig.deployWithInitBody(
        deployer.address,
        { value: grams("10"), bounce: false },
    );
    expect(deployMultisig).toHaveSuccessfulDeploy({ to: multisig.address });

    val escrow = OneStopEscrow.fromStorage(EscrowStorage {
        dealId: 1,
        parties: EscrowParties {
            buyerAddress: buyer.address,
            sellerAddress: seller.address,
        }.toCell(),
        expectedAmount: 1000000,
        fundingQueryId: 77,
        fundingExpiresAt: blockchain.now() + 3600,
        fundedQueryId: 77,
        status: STATUS_AWAITING_FUNDING,
        disputeReasonCode: 4,
        disputeOpenedBy: buyer.address,
        configuration: EscrowConfigStorage {
            configuratorAddress: deployer.address,
            expectedJettonWallet: null,
            resolverAddress: multisig.address,
        }.toCell(),
        settlement: EscrowSettlementStorage {
            cancellationRequestedBy: null,
            settlementQueryId: 0,
            lastSettlementQueryId: 0,
            settlementAction: 0,
            settlementOriginStatus: 0,
            lastDecisionNonce: 0,
        }.toCell(),
        recovery: EscrowRecoveryStorage {
            mismatchedTotal: 0,
            recoveryOperationId: 0,
            recoveryAmount: 0,
            reservedMismatchedAmount: 0,
            lastRecoveryOperationId: 0,
        }.toCell(),
    });
    val deployEscrow = escrow.deploy(deployer.address, { value: grams("1") });
    expect(deployEscrow).toHaveSuccessfulDeploy({ to: escrow.address });
    val configureEscrow = escrow.sendAny(
        deployer.address,
        ConfigureJettonWallet { jettonWalletAddress: jettonWallet.address }.toCell(),
    );
    expect(configureEscrow).toHaveSuccessfulTx({ from: deployer.address, to: escrow.address });
    val funding = TransferNotification {
        queryId: 77,
        jettonAmount: 1000000,
        transferInitiator: buyer.address,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val fundResult = escrow.sendAny(jettonWallet.address, funding.toCell());
    expect(fundResult).toHaveSuccessfulTx({ from: jettonWallet.address, to: escrow.address });
    val disputeResult = escrow.sendAny(buyer.address, OpenDispute { reasonCode: 4 }.toCell());
    expect(disputeResult).toHaveSuccessfulTx({ from: buyer.address, to: escrow.address });

    val decision = ResolverDecision {
        dealId: 1,
        operationId: 9001,
        action: ACTION_RELEASE,
        amount: 1000000,
        recipient: seller.address,
        nonce: 1,
        expiresAt: blockchain.now() + 600,
    };
    val decisionMessage = createMessage({
        bounce: true,
        dest: escrow.address,
        value: grams("0.1"),
        body: decision,
    });
    val action = SendMessageAction {
        mode: SEND_MODE_PAY_FEES_SEPARATELY,
        message: decisionMessage.messageCell,
    };
    var orderBody: DirectOrderActionsMap = [];
    orderBody.set(0, action.toCell());

    val createOrder = multisig.sendNewOrder(
        proposer.address,
        orderBody,
        blockchain.now() + 600,
        false,
        0,
        0,
        9000,
        { value: grams("2"), bounce: true },
    );
    expect(createOrder).toHaveSuccessfulTx({ from: proposer.address, to: multisig.address });

    val order = Order.fromAddress(multisig.getOrderAddress(0));
    val firstApproval = order.sendApprove(
        signer0.address,
        0,
        9002,
        { value: grams("0.1"), bounce: true },
    );
    expect(firstApproval).toNotHaveTx({ from: multisig.address, to: escrow.address });

    val secondApproval = order.sendApprove(
        signer1.address,
        1,
        9003,
        { value: grams("0.1"), bounce: true },
    );
    expect(secondApproval).toHaveSuccessfulTx({ from: multisig.address, to: escrow.address });
    expect(secondApproval).toHaveSuccessfulTx({ from: escrow.address, to: jettonWallet.address });
}
