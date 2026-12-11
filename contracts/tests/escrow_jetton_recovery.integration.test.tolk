import "@acton/emulation/network"
import "@acton/emulation/testing"
import "@acton/testing/expect"

import "../contracts/OneStopEscrow"
import "../contracts/storage"
import "../wrappers/OneStopEscrow.gen"
import "../vendor/acton-contracts/jetton-v2.1/contracts/messages"
import "../vendor/acton-contracts/jetton-v2.1/wrappers/JettonMinter.gen"
import "../vendor/acton-contracts/jetton-v2.1/wrappers/JettonWallet.gen"
import "../vendor/acton-contracts/jetton-v2.1/wrappers/utils"
import "../vendor/acton-contracts/jetton-v2.1/tests/test-utils"
import "../vendor/acton-contracts/jetton-v2.1/tests/test-utils"

type Payload = PayloadInline | PayloadInRef

get fun `test real TEP74 wallet returns mismatched funds to buyer`() {
    val (minter, deployer, _) = setupTest();
    val buyer = testing.treasury("recovery-buyer");
    val seller = testing.treasury("recovery-seller");
    val resolver = testing.treasury("recovery-resolver");

    val escrow = OneStopEscrow.fromStorage(EscrowStorage {
        dealId: 8801,
        parties: EscrowParties {
            buyerAddress: buyer.address,
            sellerAddress: seller.address,
        }.toCell(),
        expectedAmount: 1_000_000,
        fundingQueryId: 77,
        fundingExpiresAt: blockchain.now() + 3600,
        fundedQueryId: 0,
        status: STATUS_AWAITING_FUNDING,
        disputeReasonCode: 0,
        disputeOpenedBy: null,
        configuration: EscrowConfigStorage {
            configuratorAddress: deployer.address,
            expectedJettonWallet: null,
            resolverAddress: resolver.address,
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

    val deployed = escrow.deploy(deployer.address, { value: grams("1") });
    expect(deployed).toHaveSuccessfulDeploy({ to: escrow.address });

    val buyerWallet = userWallet(minter, buyer.address);
    val escrowWallet = userWallet(minter, escrow.address);
    val configured = escrow.sendAny(
        deployer.address,
        ConfigureJettonWallet { jettonWalletAddress: escrowWallet.address }.toCell(),
    );
    expect(configured).toHaveSuccessfulTx({ to: escrow.address });

    val mismatchAmount = 400_000;
    mintTo(minter, deployer, buyer.address, mismatchAmount);

    // Deposit through the canonical TEP-74 wallet path. The escrow receives a
    // real TransferNotification from its StateInit-derived Jetton wallet.
    val deposit = buyerWallet.sendAskToTransfer(
        buyer.address,
        DEFAULT_TRANSFER_MSG_VALUE,
        mismatchAmount,
        escrow.address,
        buyer.address,
        null,
        DEFAULT_FORWARD_TON_AMOUNT,
        Payload.fromCell(beginCell().endCell()),
    );
    expect(deposit).toHaveSuccessfulTx<TransferNotificationForRecipient>({
        from: escrowWallet.address,
        to: escrow.address,
    });
    expect(escrowWallet.getJettonBalance()).toEqual(mismatchAmount);
    expect(escrow.getEscrowState().status).toEqual(STATUS_AWAITING_FUNDING);
    expect(escrow.getEscrowState().mismatchedTotal).toEqual(mismatchAmount);

    // Recovery must debit the escrow's real Jetton wallet and credit the
    // buyer's real Jetton wallet; no treasury mock stands in for either wallet.
    val recovery = RecoverMismatchedFunding {
        operationId: 9001,
        amount: mismatchAmount,
    };
    val returned = escrow.sendAny(
        buyer.address,
        recovery.toCell(),
        { value: grams("0.5") },
    );
    expect(returned).toHaveSuccessfulTx<AskToTransfer>({
        from: escrow.address,
        to: escrowWallet.address,
    });
    expect(returned).toHaveSuccessfulTx<InternalTransferStep>({
        from: escrowWallet.address,
        to: buyerWallet.address,
    });
    expect(escrowWallet.getJettonBalance()).toEqual(0);
    expect(buyerWallet.getJettonBalance()).toEqual(mismatchAmount);
    expect(escrow.getEscrowState().status).toEqual(STATUS_RECOVERY_PENDING);

    val confirmed = escrow.sendAny(
        resolver.address,
        ConfirmRecovery {
            operationId: 9001,
            nonce: 1,
            expiresAt: blockchain.now() + 60,
        }.toCell(),
    );
    expect(confirmed).toHaveSuccessfulTx({ to: escrow.address });
    expect(escrow.getEscrowState().status).toEqual(STATUS_AWAITING_FUNDING);
    expect(escrow.getEscrowState().recoveryOperationId).toEqual(0);
}
