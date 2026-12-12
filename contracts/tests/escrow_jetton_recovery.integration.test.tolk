import "@acton/emulation/network"
import "@acton/emulation/testing"
import "@acton/testing/expect"

import "../contracts/OneStopEscrow"
import "../contracts/storage"
import "../wrappers/OneStopEscrow.gen"
import "../vendor/acton-contracts/jetton-v2.1/contracts/messages"
import "../vendor/acton-contracts/jetton-v2.1/tests/test-utils"
import "../vendor/acton-contracts/jetton-v2.1/wrappers/JettonMinter.gen"
import "../vendor/acton-contracts/jetton-v2.1/wrappers/JettonWallet.gen"
import "../vendor/acton-contracts/jetton-v2.1/wrappers/utils"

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
        Payload.fromCell(beginCell().storeUint(0, 1).endCell()),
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

    val wrongSender = escrow.sendAny(
        seller.address,
        ConfirmRecovery {
            operationId: 9001,
            nonce: 1,
            expiresAt: blockchain.now() + 60,
        }.toCell(),
    );
    expect(wrongSender).toHaveFailedTx({
        from: seller.address,
        to: escrow.address,
        exitCode: Errors.WrongResolver,
    });

    val wrongOperation = escrow.sendAny(
        resolver.address,
        ConfirmRecovery {
            operationId: 9002,
            nonce: 1,
            expiresAt: blockchain.now() + 60,
        }.toCell(),
    );
    expect(wrongOperation).toHaveFailedTx({
        from: resolver.address,
        to: escrow.address,
        exitCode: Errors.WrongSettlementOperation,
    });

    val expired = escrow.sendAny(
        resolver.address,
        ConfirmRecovery {
            operationId: 9001,
            nonce: 1,
            expiresAt: blockchain.now() - 1,
        }.toCell(),
    );
    expect(expired).toHaveFailedTx({
        from: resolver.address,
        to: escrow.address,
        exitCode: Errors.ExpiredDecision,
    });

    val replayedNonce = escrow.sendAny(
        resolver.address,
        ConfirmRecovery {
            operationId: 9001,
            nonce: 0,
            expiresAt: blockchain.now() + 60,
        }.toCell(),
    );
    expect(replayedNonce).toHaveFailedTx({
        from: resolver.address,
        to: escrow.address,
        exitCode: Errors.ReplayedDecision,
    });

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

    // A confirmed recovery is idempotent: replaying the original operation
    // cannot credit the buyer a second time.
    val buyerBalanceAfterRecovery = buyerWallet.getJettonBalance();
    val replayedRecovery = escrow.sendAny(
        buyer.address,
        recovery.toCell(),
        { value: grams("0.5") },
    );
    expect(replayedRecovery).toHaveFailedTx({
        from: buyer.address,
        to: escrow.address,
        exitCode: Errors.ReplayedOperation,
    });
    expect(buyerWallet.getJettonBalance()).toEqual(buyerBalanceAfterRecovery);
}

fun setupRealRecoveryEscrow(mismatchedTotal: coins): (
    JettonMinter,
    Treasury,
    Treasury,
    Treasury,
    Treasury,
    OneStopEscrow,
    JettonWallet,
    JettonWallet,
) {
    val (minter, deployer, _) = setupTest();
    val buyer = testing.treasury("recovery-case-buyer");
    val seller = testing.treasury("recovery-case-seller");
    val resolver = testing.treasury("recovery-case-resolver");

    val escrow = OneStopEscrow.fromStorage(EscrowStorage {
        dealId: 8802,
        parties: EscrowParties {
            buyerAddress: buyer.address,
            sellerAddress: seller.address,
        }.toCell(),
        expectedAmount: 1_000_000,
        fundingQueryId: 78,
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
            mismatchedTotal,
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

    return (
        minter,
        deployer,
        buyer,
        seller,
        resolver,
        escrow,
        buyerWallet,
        escrowWallet,
    );
}

get fun `test seller cannot recover mismatched funding`() {
    val (
        _,
        _,
        _,
        seller,
        _,
        escrow,
        _,
        _,
    ) = setupRealRecoveryEscrow(400_000);
    val result = escrow.sendAny(
        seller.address,
        RecoverMismatchedFunding {
            operationId: 9101,
            amount: 1,
        }.toCell(),
    );
    expect(result).toHaveFailedTx({
        from: seller.address,
        to: escrow.address,
        exitCode: Errors.NotAuthorizedRecovery,
    });
}

get fun `test outsider cannot recover mismatched funding`() {
    val (
        _,
        _,
        _,
        _,
        _,
        escrow,
        _,
        _,
    ) = setupRealRecoveryEscrow(400_000);
    val outsider = testing.treasury("recovery-outsider");
    val result = escrow.sendAny(
        outsider.address,
        RecoverMismatchedFunding {
            operationId: 9102,
            amount: 1,
        }.toCell(),
    );
    expect(result).toHaveFailedTx({
        from: outsider.address,
        to: escrow.address,
        exitCode: Errors.NotAuthorizedRecovery,
    });
}

get fun `test buyer cannot recover more than recorded mismatched funding`() {
    val (
        _,
        _,
        buyer,
        _,
        _,
        escrow,
        _,
        _,
    ) = setupRealRecoveryEscrow(400_000);
    val result = escrow.sendAny(
        buyer.address,
        RecoverMismatchedFunding {
            operationId: 9103,
            amount: 400_001,
        }.toCell(),
    );
    expect(result).toHaveFailedTx({
        from: buyer.address,
        to: escrow.address,
        exitCode: Errors.ExceedsMismatched,
    });
}

get fun `test zero amount recovery is rejected`() {
    val (
        _,
        _,
        buyer,
        _,
        _,
        escrow,
        _,
        _,
    ) = setupRealRecoveryEscrow(400_000);
    val result = escrow.sendAny(
        buyer.address,
        RecoverMismatchedFunding {
            operationId: 9104,
            amount: 0,
        }.toCell(),
    );
    expect(result).toHaveFailedTx({
        from: buyer.address,
        to: escrow.address,
        exitCode: Errors.InvalidAmount,
    });
}

get fun `test recovery is rejected after deal is funded`() {
    val (
        minter,
        deployer,
        buyer,
        _,
        _,
        escrow,
        buyerWallet,
        _,
    ) = setupRealRecoveryEscrow(400_000);
    mintTo(minter, deployer, buyer.address, 1_000_000);
    val deposit = buyerWallet.sendAskToTransfer(
        buyer.address,
        DEFAULT_TRANSFER_MSG_VALUE,
        1_000_000,
        escrow.address,
        buyer.address,
        null,
        DEFAULT_FORWARD_TON_AMOUNT,
        Payload.fromCell(beginCell().storeUint(0, 1).endCell()),
    );
    expect(deposit).toHaveSuccessfulTx<TransferNotificationForRecipient>({
        from: buyerWallet.address,
        to: escrow.address,
    });
    expect(escrow.getEscrowState().status).toEqual(STATUS_FUNDED);

    val result = escrow.sendAny(
        buyer.address,
        RecoverMismatchedFunding {
            operationId: 9105,
            amount: 1,
        }.toCell(),
    );
    expect(result).toHaveFailedTx({
        from: buyer.address,
        to: escrow.address,
        exitCode: Errors.InvalidState,
    });
}

get fun `test zero forward ton amount does not create a recovery notification`() {
    val (
        minter,
        deployer,
        buyer,
        _,
        _,
        escrow,
        buyerWallet,
        escrowWallet,
    ) = setupRealRecoveryEscrow(0);
    mintTo(minter, deployer, buyer.address, 500_000);
    val deposit = buyerWallet.sendAskToTransfer(
        buyer.address,
        DEFAULT_TRANSFER_MSG_VALUE,
        500_000,
        escrow.address,
        buyer.address,
        null,
        0,
        Payload.fromCell(beginCell().storeUint(0, 1).endCell()),
    );
    expect(deposit).toHaveSuccessfulTx<InternalTransferStep>({
        from: buyerWallet.address,
        to: escrowWallet.address,
    });
    expect(escrowWallet.getJettonBalance()).toEqual(500_000);
    expect(escrow.getEscrowState().status).toEqual(STATUS_AWAITING_FUNDING);
    expect(escrow.getEscrowState().mismatchedTotal).toEqual(0);

    val recovery = escrow.sendAny(
        buyer.address,
        RecoverMismatchedFunding {
            operationId: 9106,
            amount: 1,
        }.toCell(),
    );
    expect(recovery).toHaveFailedTx({
        from: buyer.address,
        to: escrow.address,
        exitCode: Errors.ExceedsMismatched,
    });
}

get fun `test real jetton wallet bounce restores recovery accounting and permits a fresh retry id`() {
    val (
        _,
        _,
        _,
        _,
        resolver,
        escrow,
        _,
        escrowWallet,
    ) = setupRealRecoveryEscrow(400_000);

    // The accounting reservation exists, but the real escrow Jetton wallet has
    // no tokens. Its insufficient-balance failure must bounce back to escrow.
    val first = escrow.sendAny(
        resolver.address,
        RecoverMismatchedFunding {
            operationId: 9201,
            amount: 400_000,
        }.toCell(),
        { value: grams("0.5"), bounce: true },
    );
    expect(first).toHaveSuccessfulTx<AskToTransfer>({
        from: escrow.address,
        to: escrowWallet.address,
    });
    expect(first).toHaveSuccessfulTx({
        from: escrowWallet.address,
        to: escrow.address,
    });

    val restored = escrow.getEscrowState();
    expect(restored.status).toEqual(STATUS_AWAITING_FUNDING);
    expect(restored.mismatchedTotal).toEqual(400_000);
    expect(restored.recoveryOperationId).toEqual(0);
    expect(restored.recoveryAmount).toEqual(0);
    expect(restored.reservedMismatchedAmount).toEqual(0);
    expect(restored.lastRecoveryOperationId).toEqual(9201);

    val replay = escrow.sendAny(
        resolver.address,
        RecoverMismatchedFunding {
            operationId: 9201,
            amount: 400_000,
        }.toCell(),
    );
    expect(replay).toHaveFailedTx({
        from: resolver.address,
        to: escrow.address,
        exitCode: Errors.ReplayedOperation,
    });

    val retry = escrow.sendAny(
        resolver.address,
        RecoverMismatchedFunding {
            operationId: 9202,
            amount: 400_000,
        }.toCell(),
        { value: grams("0.5"), bounce: true },
    );
    expect(retry).toHaveSuccessfulTx<AskToTransfer>({
        from: escrow.address,
        to: escrowWallet.address,
    });
    expect(retry).toHaveSuccessfulTx({
        from: escrowWallet.address,
        to: escrow.address,
    });
    expect(escrow.getEscrowState().status).toEqual(STATUS_AWAITING_FUNDING);
    expect(escrow.getEscrowState().mismatchedTotal).toEqual(400_000);
    expect(escrow.getEscrowState().lastRecoveryOperationId).toEqual(9202);
}
