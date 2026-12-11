import "@acton/emulation/network"
import "@acton/emulation/testing"
import "@acton/testing/expect"

import "./mocks/TestRejectingJettonWallet"
import "../contracts/OneStopEscrow"
import "../contracts/storage"
import "../wrappers/OneStopEscrow.gen"
import "../wrappers/TestRejectingJettonWallet.gen"

fun setupEscrow(status: uint8): (OneStopEscrow, Treasury, Treasury, Treasury) {
    val deployer = testing.treasury("deployer");
    val buyer = testing.treasury("buyer");
    val seller = testing.treasury("seller");
    val jettonWallet = testing.treasury("expected-jetton-wallet");

    val contract = OneStopEscrow.fromStorage(EscrowStorage {
        dealId: 1,
        parties: EscrowParties {
            buyerAddress: buyer.address,
            sellerAddress: seller.address,
        }.toCell(),
        expectedAmount: 1000000,
        fundingQueryId: 77,
        fundingExpiresAt: blockchain.now() + 3600,
        fundedQueryId: 0,
        status: STATUS_AWAITING_FUNDING,
        disputeReasonCode: 0,
        disputeOpenedBy: null,
        configuration: EscrowConfigStorage {
            configuratorAddress: deployer.address,
            expectedJettonWallet: null,
            resolverAddress: jettonWallet.address,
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
    val deployed = contract.deploy(deployer.address, { value: grams("1") });
    expect(deployed).toHaveSuccessfulDeploy({ to: contract.address });
    val configured = contract.sendAny(
        deployer.address,
        ConfigureJettonWallet { jettonWalletAddress: jettonWallet.address }.toCell(),
    );
    expect(configured).toHaveSuccessfulTx({ from: deployer.address, to: contract.address });
    if (status == STATUS_FUNDED || status == STATUS_DISPUTED) {
        val funding = TransferNotification {
            queryId: 77,
            jettonAmount: 1000000,
            transferInitiator: buyer.address,
            forwardPayload: beginCell().endCell().beginParse(),
        };
        val funded = contract.sendAny(jettonWallet.address, funding.toCell());
        expect(funded).toHaveSuccessfulTx({ from: jettonWallet.address, to: contract.address });
    }
    if (status == STATUS_DISPUTED) {
        val dispute = contract.sendAny(buyer.address, OpenDispute { reasonCode: 4 }.toCell());
        expect(dispute).toHaveSuccessfulTx({ from: buyer.address, to: contract.address });
    }
    return (contract, buyer, seller, jettonWallet);
}

fun setupUnconfiguredEscrow(): (OneStopEscrow, Treasury, Treasury, Treasury, Treasury) {
    val deployer = testing.treasury("config-deployer");
    val outsider = testing.treasury("config-outsider");
    val buyer = testing.treasury("config-buyer");
    val seller = testing.treasury("config-seller");
    val jettonWallet = testing.treasury("config-jetton-wallet");
    val resolver = testing.treasury("config-resolver");

    val contract = OneStopEscrow.fromStorage(EscrowStorage {
        dealId: 3,
        parties: EscrowParties {
            buyerAddress: buyer.address,
            sellerAddress: seller.address,
        }.toCell(),
        expectedAmount: 1000000,
        fundingQueryId: 99,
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
    val deployed = contract.deploy(deployer.address, { value: grams("1") });
    expect(deployed).toHaveSuccessfulDeploy({ to: contract.address });
    return (contract, deployer, outsider, buyer, jettonWallet);
}

fun setupEscrowWithRejectingJettonWallet(): (
    OneStopEscrow,
    Treasury,
    Treasury,
    TestRejectingJettonWallet,
) {
    val deployer = testing.treasury("bounce-deployer");
    val buyer = testing.treasury("bounce-buyer");
    val seller = testing.treasury("bounce-seller");
    val resolver = testing.treasury("bounce-resolver");

    val mockWallet = TestRejectingJettonWallet.fromStorage(
        TestRejectingJettonWalletStorage { buyerAddress: buyer.address },
    );
    val mockDeploy = mockWallet.deploy(deployer.address, { value: grams("1") });
    expect(mockDeploy).toHaveSuccessfulDeploy({ to: mockWallet.address });

    val contract = OneStopEscrow.fromStorage(EscrowStorage {
        dealId: 4,
        parties: EscrowParties {
            buyerAddress: buyer.address,
            sellerAddress: seller.address,
        }.toCell(),
        expectedAmount: 1000000,
        fundingQueryId: 120,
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
    val deployed = contract.deploy(deployer.address, { value: grams("1") });
    expect(deployed).toHaveSuccessfulDeploy({ to: contract.address });
    val configured = contract.sendAny(
        deployer.address,
        ConfigureJettonWallet { jettonWalletAddress: mockWallet.address }.toCell(),
    );
    expect(configured).toHaveSuccessfulTx({ from: deployer.address, to: contract.address });

    val funding = MockFundEscrow {
        escrowAddress: contract.address,
        queryId: 120,
        amount: 1000000,
    };
    val funded = mockWallet.sendAny(
        buyer.address,
        funding.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(funded).toHaveSuccessfulTx({ from: buyer.address, to: mockWallet.address });
    expect(funded).toHaveSuccessfulTx({ from: mockWallet.address, to: contract.address });
    return (contract, buyer, seller, mockWallet);
}

get fun `test exact buyer jetton notification funds deal`() {
    val (contract, buyer, _, jettonWallet) = setupEscrow(STATUS_AWAITING_FUNDING);
    val message = TransferNotification {
        queryId: 77,
        jettonAmount: 1000000,
        transferInitiator: buyer.address,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val result = contract.sendAny(jettonWallet.address, message.toCell());
    expect(result).toHaveSuccessfulTx({
        from: jettonWallet.address,
        to: contract.address,
    });
}

get fun `test wrong jetton wallet cannot fund deal`() {
    val (contract, buyer, _, _) = setupEscrow(STATUS_AWAITING_FUNDING);
    val fakeWallet = testing.treasury("fake-jetton-wallet");
    val message = TransferNotification {
        queryId: 77,
        jettonAmount: 1000000,
        transferInitiator: buyer.address,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val result = contract.sendAny(fakeWallet.address, message.toCell());
    expect(result).toHaveFailedTx({
        from: fakeWallet.address,
        to: contract.address,
        exitCode: Errors.WrongJettonWallet,
    });
}

get fun `test non participant cannot open dispute`() {
    val (contract, _, _, _) = setupEscrow(STATUS_FUNDED);
    val outsider = testing.treasury("outsider");
    val result = contract.sendAny(outsider.address, OpenDispute { reasonCode: 1 }.toCell());
    expect(result).toHaveFailedTx({
        from: outsider.address,
        to: contract.address,
        exitCode: Errors.NotParticipant,
    });
}

get fun `test wrong amount is recorded without funding deal`() {
    val (contract, buyer, _, jettonWallet) = setupEscrow(STATUS_AWAITING_FUNDING);
    val message = TransferNotification {
        queryId: 77,
        jettonAmount: 999999,
        transferInitiator: buyer.address,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val result = contract.sendAny(jettonWallet.address, message.toCell());
    expect(result).toHaveSuccessfulTx({ from: jettonWallet.address, to: contract.address });
    expect(contract.getEscrowState().status).toEqual(STATUS_AWAITING_FUNDING);
    expect(contract.getEscrowState().mismatchedTotal).toEqual(999999);
}

get fun `test wrong buyer is recorded without funding deal`() {
    val (contract, _, _, jettonWallet) = setupEscrow(STATUS_AWAITING_FUNDING);
    val impostor = testing.treasury("impostor");
    val message = TransferNotification {
        queryId: 77,
        jettonAmount: 1000000,
        transferInitiator: impostor.address,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val result = contract.sendAny(jettonWallet.address, message.toCell());
    expect(result).toHaveSuccessfulTx({ from: jettonWallet.address, to: contract.address });
    expect(contract.getEscrowState().status).toEqual(STATUS_AWAITING_FUNDING);
    expect(contract.getEscrowState().mismatchedTotal).toEqual(1000000);
}

get fun `test wrong query id is recorded without funding deal`() {
    val (contract, buyer, _, jettonWallet) = setupEscrow(STATUS_AWAITING_FUNDING);
    val message = TransferNotification {
        queryId: 78,
        jettonAmount: 1000000,
        transferInitiator: buyer.address,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val result = contract.sendAny(jettonWallet.address, message.toCell());
    expect(result).toHaveSuccessfulTx({ from: jettonWallet.address, to: contract.address });
    expect(contract.getEscrowState().status).toEqual(STATUS_AWAITING_FUNDING);
    expect(contract.getEscrowState().mismatchedTotal).toEqual(1000000);
}

get fun `test duplicate funding notification is rejected`() {
    val (contract, buyer, _, jettonWallet) = setupEscrow(STATUS_AWAITING_FUNDING);
    val message = TransferNotification {
        queryId: 77,
        jettonAmount: 1000000,
        transferInitiator: buyer.address,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val first = contract.sendAny(jettonWallet.address, message.toCell());
    expect(first).toHaveSuccessfulTx({
        from: jettonWallet.address,
        to: contract.address,
    });
    val duplicate = contract.sendAny(jettonWallet.address, message.toCell());
    expect(duplicate).toHaveFailedTx({
        from: jettonWallet.address,
        to: contract.address,
        exitCode: Errors.InvalidState,
    });
}

get fun `test resolver cannot recover more than recorded mismatched funding`() {
    val (contract, _, _, jettonWallet) = setupEscrow(STATUS_AWAITING_FUNDING);
    val mismatch = TransferNotification {
        queryId: 78,
        jettonAmount: 400000,
        transferInitiator: null,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val recorded = contract.sendAny(jettonWallet.address, mismatch.toCell());
    expect(recorded).toHaveSuccessfulTx({ to: contract.address });

    // Use the configured resolver address from this escrow's setup, not an
    // unrelated account, to exercise the resolver authorization branch.
    val state = contract.getEscrowState();
    val recovery = RecoverMismatchedFunding {
        operationId: 9001,
        amount: 400001,
    };
    val result = contract.sendAny(state.resolverAddress, recovery.toCell());
    expect(result).toHaveFailedTx({
        from: state.resolverAddress,
        to: contract.address,
        exitCode: Errors.ExceedsMismatched,
    });
}

get fun `test missing transfer initiator is recorded without funding deal`() {
    val (contract, _, _, jettonWallet) = setupEscrow(STATUS_AWAITING_FUNDING);
    val message = TransferNotification {
        queryId: 77,
        jettonAmount: 1000000,
        transferInitiator: null,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val result = contract.sendAny(jettonWallet.address, message.toCell());
    expect(result).toHaveSuccessfulTx({ from: jettonWallet.address, to: contract.address });
    expect(contract.getEscrowState().status).toEqual(STATUS_AWAITING_FUNDING);
    expect(contract.getEscrowState().mismatchedTotal).toEqual(1000000);
}

get fun `test seller can open dispute`() {
    val (contract, _, seller, _) = setupEscrow(STATUS_FUNDED);
    val result = contract.sendAny(seller.address, OpenDispute { reasonCode: 2 }.toCell());
    expect(result).toHaveSuccessfulTx({
        from: seller.address,
        to: contract.address,
    });
}

get fun `test buyer opens dispute`() {
    val (contract, buyer, _, _) = setupEscrow(STATUS_FUNDED);
    val result = contract.sendAny(buyer.address, OpenDispute { reasonCode: 4 }.toCell());
    expect(result).toHaveSuccessfulTx({
        from: buyer.address,
        to: contract.address,
    });
}

get fun `test dispute cannot be opened before funding`() {
    val (contract, buyer, _, _) = setupEscrow(STATUS_AWAITING_FUNDING);
    val result = contract.sendAny(buyer.address, OpenDispute { reasonCode: 3 }.toCell());
    expect(result).toHaveFailedTx({
        from: buyer.address,
        to: contract.address,
        exitCode: Errors.InvalidState,
    });
}

get fun `test funding is rejected after dispute freeze`() {
    val (contract, buyer, _, jettonWallet) = setupEscrow(STATUS_DISPUTED);
    val message = TransferNotification {
        queryId: 77,
        jettonAmount: 1000000,
        transferInitiator: buyer.address,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val result = contract.sendAny(jettonWallet.address, message.toCell());
    expect(result).toHaveFailedTx({
        from: jettonWallet.address,
        to: contract.address,
        exitCode: Errors.InvalidState,
    });
}

get fun `test unknown message opcode is rejected`() {
    val (contract, _, _, _) = setupEscrow(STATUS_AWAITING_FUNDING);
    val unknownMessage = beginCell().storeUint(0xdeadbeef, 32).endCell();
    val result = contract.sendAny(testing.treasury("unknown-sender").address, unknownMessage);
    expect(result).toHaveFailedTx({
        to: contract.address,
        exitCode: Errors.UnknownMessage,
    });
}

get fun `test dispute cannot be opened twice`() {
    val (contract, buyer, _, _) = setupEscrow(STATUS_FUNDED);
    val first = contract.sendAny(buyer.address, OpenDispute { reasonCode: 1 }.toCell());
    expect(first).toHaveSuccessfulTx({
        from: buyer.address,
        to: contract.address,
    });
    val second = contract.sendAny(buyer.address, OpenDispute { reasonCode: 2 }.toCell());
    expect(second).toHaveFailedTx({
        from: buyer.address,
        to: contract.address,
        exitCode: Errors.InvalidState,
    });
}

get fun `test buyer receipt starts seller payout through escrow jetton wallet`() {
    val (contract, buyer, _, jettonWallet) = setupEscrow(STATUS_FUNDED);
    val result = contract.sendAny(buyer.address, ConfirmReceived { operationId: 100 }.toCell());
    expect(result).toHaveSuccessfulTx({
        from: contract.address,
        to: jettonWallet.address,
    });
}

get fun `test seller cannot confirm buyer receipt`() {
    val (contract, _, seller, _) = setupEscrow(STATUS_FUNDED);
    val result = contract.sendAny(seller.address, ConfirmReceived { operationId: 101 }.toCell());
    expect(result).toHaveFailedTx({
        from: seller.address,
        to: contract.address,
        exitCode: Errors.NotBuyer,
    });
}

get fun `test mutual cancellation starts buyer refund`() {
    val (contract, buyer, seller, jettonWallet) = setupEscrow(STATUS_FUNDED);
    val request = contract.sendAny(buyer.address, RequestCancellation {}.toCell());
    expect(request).toHaveSuccessfulTx({ to: contract.address });
    val accepted = contract.sendAny(
        seller.address,
        AcceptCancellation { operationId: 102 }.toCell(),
    );
    expect(accepted).toHaveSuccessfulTx({
        from: contract.address,
        to: jettonWallet.address,
    });
}

get fun `test cancellation requester cannot accept own request`() {
    val (contract, buyer, _, _) = setupEscrow(STATUS_FUNDED);
    contract.sendAny(buyer.address, RequestCancellation {}.toCell());
    val result = contract.sendAny(buyer.address, AcceptCancellation { operationId: 103 }.toCell());
    expect(result).toHaveFailedTx({
        from: buyer.address,
        to: contract.address,
        exitCode: Errors.CancellationRequester,
    });
}

get fun `test disputed deal accepts resolver release only to seller`() {
    val (contract, _, seller, jettonWallet) = setupEscrow(STATUS_DISPUTED);
    val decision = ResolverDecision {
        dealId: 1,
        operationId: 104,
        action: ACTION_RELEASE,
        amount: 1000000,
        recipient: seller.address,
        nonce: 1,
        expiresAt: blockchain.now() + 60,
    };
    val result = contract.sendAny(jettonWallet.address, decision.toCell());
    expect(result).toHaveSuccessfulTx({
        from: contract.address,
        to: jettonWallet.address,
    });
}

get fun `test disputed deal rejects resolver decision from wrong sender`() {
    val (contract, _, seller, _) = setupEscrow(STATUS_DISPUTED);
    val outsider = testing.treasury("outsider");
    val decision = ResolverDecision {
        dealId: 1,
        operationId: 105,
        action: ACTION_RELEASE,
        amount: 1000000,
        recipient: seller.address,
        nonce: 1,
        expiresAt: blockchain.now() + 60,
    };
    val result = contract.sendAny(outsider.address, decision.toCell());
    expect(result).toHaveFailedTx({
        from: outsider.address,
        to: contract.address,
        exitCode: Errors.WrongResolver,
    });
}

get fun `test resolver cannot release to a different recipient`() {
    val (contract, buyer, _, jettonWallet) = setupEscrow(STATUS_DISPUTED);
    val decision = ResolverDecision {
        dealId: 1,
        operationId: 106,
        action: ACTION_RELEASE,
        amount: 1000000,
        recipient: buyer.address,
        nonce: 1,
        expiresAt: blockchain.now() + 60,
    };
    val result = contract.sendAny(jettonWallet.address, decision.toCell());
    expect(result).toHaveFailedTx({
        from: jettonWallet.address,
        to: contract.address,
        exitCode: Errors.WrongRecipient,
    });
}

get fun `test resolver rejects wrong deal amount and expired decision`() {
    val (contract, _, seller, jettonWallet) = setupEscrow(STATUS_DISPUTED);
    val wrongDeal = ResolverDecision {
        dealId: 2,
        operationId: 107,
        action: ACTION_RELEASE,
        amount: 1000000,
        recipient: seller.address,
        nonce: 1,
        expiresAt: blockchain.now() + 60,
    };
    val badDealResult = contract.sendAny(jettonWallet.address, wrongDeal.toCell());
    expect(badDealResult).toHaveFailedTx({ exitCode: Errors.WrongDeal });
    val wrongAmount = ResolverDecision {
        dealId: 1,
        operationId: 108,
        action: ACTION_RELEASE,
        amount: 999999,
        recipient: seller.address,
        nonce: 1,
        expiresAt: blockchain.now() + 60,
    };
    val badAmountResult = contract.sendAny(jettonWallet.address, wrongAmount.toCell());
    expect(badAmountResult).toHaveFailedTx({ exitCode: Errors.WrongAmount });
    val expired = ResolverDecision {
        dealId: 1,
        operationId: 109,
        action: ACTION_RELEASE,
        amount: 1000000,
        recipient: seller.address,
        nonce: 1,
        expiresAt: blockchain.now() - 1,
    };
    val expiredResult = contract.sendAny(jettonWallet.address, expired.toCell());
    expect(expiredResult).toHaveFailedTx({ exitCode: Errors.ExpiredDecision });
}

get fun `test buyer cannot confirm receipt while cancellation is pending`() {
    val (contract, buyer, seller, _) = setupEscrow(STATUS_FUNDED);
    contract.sendAny(seller.address, RequestCancellation {}.toCell());
    val result = contract.sendAny(buyer.address, ConfirmReceived { operationId: 110 }.toCell());
    expect(result).toHaveFailedTx({
        from: buyer.address,
        to: contract.address,
        exitCode: Errors.CancellationPending,
    });
}

get fun `test disputed deal accepts resolver refund only to buyer`() {
    val (contract, buyer, _, jettonWallet) = setupEscrow(STATUS_DISPUTED);
    val decision = ResolverDecision {
        dealId: 1,
        operationId: 111,
        action: ACTION_REFUND,
        amount: 1000000,
        recipient: buyer.address,
        nonce: 1,
        expiresAt: blockchain.now() + 60,
    };
    val result = contract.sendAny(jettonWallet.address, decision.toCell());
    expect(result).toHaveSuccessfulTx({
        from: contract.address,
        to: jettonWallet.address,
    });
}

get fun `test resolver rejects unsupported settlement action`() {
    val (contract, buyer, _, jettonWallet) = setupEscrow(STATUS_DISPUTED);
    val decision = ResolverDecision {
        dealId: 1,
        operationId: 112,
        action: 3,
        amount: 1000000,
        recipient: buyer.address,
        nonce: 1,
        expiresAt: blockchain.now() + 60,
    };
    val result = contract.sendAny(jettonWallet.address, decision.toCell());
    expect(result).toHaveFailedTx({
        from: jettonWallet.address,
        to: contract.address,
        exitCode: Errors.WrongAction,
    });
}

get fun `test funding is rejected until jetton wallet is configured`() {
    val (contract, _, _, buyer, jettonWallet) = setupUnconfiguredEscrow();
    val funding = TransferNotification {
        queryId: 99,
        jettonAmount: 1000000,
        transferInitiator: buyer.address,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val result = contract.sendAny(jettonWallet.address, funding.toCell());
    expect(result).toHaveFailedTx({
        from: jettonWallet.address,
        to: contract.address,
        exitCode: Errors.WalletNotConfigured,
    });
}

get fun `test only configured deployer can set jetton wallet`() {
    val (contract, _, outsider, _, jettonWallet) = setupUnconfiguredEscrow();
    val result = contract.sendAny(
        outsider.address,
        ConfigureJettonWallet { jettonWalletAddress: jettonWallet.address }.toCell(),
    );
    expect(result).toHaveFailedTx({
        from: outsider.address,
        to: contract.address,
        exitCode: Errors.NotConfigurator,
    });
}

get fun `test configurator can set jetton wallet only once`() {
    val (contract, deployer, _, _, jettonWallet) = setupUnconfiguredEscrow();
    val first = contract.sendAny(
        deployer.address,
        ConfigureJettonWallet { jettonWalletAddress: jettonWallet.address }.toCell(),
    );
    expect(first).toHaveSuccessfulTx({ from: deployer.address, to: contract.address });
    val second = contract.sendAny(
        deployer.address,
        ConfigureJettonWallet { jettonWalletAddress: randomAddress("second-wallet") }.toCell(),
    );
    expect(second).toHaveFailedTx({
        from: deployer.address,
        to: contract.address,
        exitCode: Errors.WalletAlreadyConfigured,
    });
}

get fun `test bounced payout request restores funded state and preserves idempotency`() {
    val (contract, buyer, _, mockWallet) = setupEscrowWithRejectingJettonWallet();
    val result = contract.sendAny(
        buyer.address,
        ConfirmReceived { operationId: 120 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(result).toHaveSuccessfulTx({ from: mockWallet.address, to: contract.address });

    val state = contract.getEscrowState();
    expect(state.status).toEqual(STATUS_FUNDED);
    expect(state.settlementQueryId).toEqual(0);
    expect(state.lastSettlementQueryId).toEqual(120);

    val duplicate = contract.sendAny(
        buyer.address,
        ConfirmReceived { operationId: 120 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(duplicate).toHaveFailedTx({
        from: buyer.address,
        to: contract.address,
        exitCode: Errors.ReplayedOperation,
    });

    val retry = contract.sendAny(
        buyer.address,
        ConfirmReceived { operationId: 122 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(retry).toHaveSuccessfulTx({ from: mockWallet.address, to: contract.address });
    expect(contract.getEscrowState().lastSettlementQueryId).toEqual(122);
}

get fun `test bounced refund request restores funded state and keeps mutual cancellation request`() {
    val (contract, buyer, seller, mockWallet) = setupEscrowWithRejectingJettonWallet();
    val requested = contract.sendAny(buyer.address, RequestCancellation {}.toCell());
    expect(requested).toHaveSuccessfulTx({ from: buyer.address, to: contract.address });

    val result = contract.sendAny(
        seller.address,
        AcceptCancellation { operationId: 121 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(result).toHaveSuccessfulTx({ from: mockWallet.address, to: contract.address });

    val state = contract.getEscrowState();
    expect(state.status).toEqual(STATUS_FUNDED);
    expect(state.settlementQueryId).toEqual(0);
    expect(state.lastSettlementQueryId).toEqual(121);
    expect(state.cancellationRequestedBy).toEqual(buyer.address);

    val duplicate = contract.sendAny(
        seller.address,
        AcceptCancellation { operationId: 121 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(duplicate).toHaveFailedTx({
        from: seller.address,
        to: contract.address,
        exitCode: Errors.ReplayedOperation,
    });

    val retry = contract.sendAny(
        seller.address,
        AcceptCancellation { operationId: 122 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(retry).toHaveSuccessfulTx({ from: mockWallet.address, to: contract.address });
    expect(contract.getEscrowState().lastSettlementQueryId).toEqual(122);
}

get fun `test resolver can restore funded state after verified downstream payout failure`() {
    val (contract, buyer, _, resolver) = setupEscrow(STATUS_FUNDED);
    val started = contract.sendAny(
        buyer.address,
        ConfirmReceived { operationId: 130 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(started).toHaveSuccessfulTx({ from: buyer.address, to: contract.address });
    expect(contract.getEscrowState().status).toEqual(3);

    val recovered = contract.sendAny(
        resolver.address,
        ResolverSettlementFailure {
            dealId: 1,
            operationId: 130,
            nonce: 1,
            expiresAt: blockchain.now() + 60,
        }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(recovered).toHaveSuccessfulTx({ from: resolver.address, to: contract.address });

    val state = contract.getEscrowState();
    expect(state.status).toEqual(STATUS_FUNDED);
    expect(state.settlementQueryId).toEqual(0);
    expect(state.lastSettlementQueryId).toEqual(130);
    expect(state.settlementAction).toEqual(0);
    expect(state.settlementOriginStatus).toEqual(0);
    expect(state.lastDecisionNonce).toEqual(1);
}

get fun `test settlement failure recovery requires resolver and exact pending operation`() {
    val (contract, buyer, seller, resolver) = setupEscrow(STATUS_FUNDED);
    val started = contract.sendAny(
        buyer.address,
        ConfirmReceived { operationId: 140 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(started).toHaveSuccessfulTx({ from: buyer.address, to: contract.address });

    val unauthorized = contract.sendAny(
        seller.address,
        ResolverSettlementFailure {
            dealId: 1,
            operationId: 140,
            nonce: 1,
            expiresAt: blockchain.now() + 60,
        }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(unauthorized).toHaveFailedTx({
        from: seller.address,
        to: contract.address,
        exitCode: Errors.WrongResolver,
    });

    val wrongOperation = contract.sendAny(
        resolver.address,
        ResolverSettlementFailure {
            dealId: 1,
            operationId: 141,
            nonce: 1,
            expiresAt: blockchain.now() + 60,
        }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(wrongOperation).toHaveFailedTx({
        from: resolver.address,
        to: contract.address,
        exitCode: Errors.WrongSettlementOperation,
    });
}

get fun `test settlement failure recovery rejects expired and replayed decisions`() {
    val (contract, buyer, _, resolver) = setupEscrow(STATUS_FUNDED);
    val started = contract.sendAny(
        buyer.address,
        ConfirmReceived { operationId: 150 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(started).toHaveSuccessfulTx({ from: buyer.address, to: contract.address });

    val expired = contract.sendAny(
        resolver.address,
        ResolverSettlementFailure {
            dealId: 1,
            operationId: 150,
            nonce: 1,
            expiresAt: blockchain.now() - 1,
        }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(expired).toHaveFailedTx({
        from: resolver.address,
        to: contract.address,
        exitCode: Errors.ExpiredDecision,
    });

    val recovered = contract.sendAny(
        resolver.address,
        ResolverSettlementFailure {
            dealId: 1,
            operationId: 150,
            nonce: 1,
            expiresAt: blockchain.now() + 60,
        }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(recovered).toHaveSuccessfulTx({ from: resolver.address, to: contract.address });

    val nextStarted = contract.sendAny(
        buyer.address,
        ConfirmReceived { operationId: 151 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(nextStarted).toHaveSuccessfulTx({ from: buyer.address, to: contract.address });

    val replayedNonce = contract.sendAny(
        resolver.address,
        ResolverSettlementFailure {
            dealId: 1,
            operationId: 151,
            nonce: 1,
            expiresAt: blockchain.now() + 60,
        }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(replayedNonce).toHaveFailedTx({
        from: resolver.address,
        to: contract.address,
        exitCode: Errors.ReplayedDecision,
    });
}

fun setupEscrowWithFundingExpiry(fundingExpiresAt: uint32): (
    OneStopEscrow,
    Treasury,
    Treasury,
    Treasury,
) {
    val deployer = testing.treasury("expiry-deployer");
    val buyer = testing.treasury("expiry-buyer");
    val seller = testing.treasury("expiry-seller");
    val jettonWallet = testing.treasury("expiry-jetton-wallet");
    val contract = OneStopEscrow.fromStorage(EscrowStorage {
        dealId: 55,
        parties: EscrowParties {
            buyerAddress: buyer.address,
            sellerAddress: seller.address,
        }.toCell(),
        expectedAmount: 1000000,
        fundingQueryId: 555,
        fundingExpiresAt,
        fundedQueryId: 0,
        status: STATUS_AWAITING_FUNDING,
        disputeReasonCode: 0,
        disputeOpenedBy: null,
        configuration: EscrowConfigStorage {
            configuratorAddress: deployer.address,
            expectedJettonWallet: null,
            resolverAddress: jettonWallet.address,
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
    val deployed = contract.deploy(deployer.address, { value: grams("1") });
    expect(deployed).toHaveSuccessfulDeploy({ to: contract.address });
    val configured = contract.sendAny(
        deployer.address,
        ConfigureJettonWallet { jettonWalletAddress: jettonWallet.address }.toCell(),
    );
    expect(configured).toHaveSuccessfulTx({ from: deployer.address, to: contract.address });
    return (contract, buyer, seller, jettonWallet);
}

get fun `test late funding is marked refundable and buyer can start refund`() {
    val (contract, buyer, _, jettonWallet) = setupEscrowWithFundingExpiry(blockchain.now() - 1);
    val funding = TransferNotification {
        queryId: 555,
        jettonAmount: 1000000,
        transferInitiator: buyer.address,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val fundedLate = contract.sendAny(jettonWallet.address, funding.toCell());
    expect(fundedLate).toHaveSuccessfulTx({ from: jettonWallet.address, to: contract.address });
    expect(contract.getEscrowState().status).toEqual(5);
    expect(contract.getEscrowState().fundedQueryId).toEqual(555);

    val payout = contract.sendAny(
        buyer.address,
        ConfirmReceived { operationId: 180 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(payout).toHaveFailedTx({
        from: buyer.address,
        to: contract.address,
        exitCode: Errors.InvalidState,
    });

    val refund = contract.sendAny(
        buyer.address,
        RefundExpiredFunding { operationId: 181 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(refund).toHaveSuccessfulTx({ from: contract.address, to: jettonWallet.address });
    val state = contract.getEscrowState();
    expect(state.status).toEqual(4);
    expect(state.settlementQueryId).toEqual(181);
    expect(state.settlementOriginStatus).toEqual(5);
    val recovered = contract.sendAny(
        jettonWallet.address,
        ResolverSettlementFailure {
            dealId: 55,
            operationId: 181,
            nonce: 1,
            expiresAt: blockchain.now() + 60,
        }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(recovered).toHaveSuccessfulTx({ from: jettonWallet.address, to: contract.address });
    val recoveredState = contract.getEscrowState();
    expect(recoveredState.status).toEqual(5);
    expect(recoveredState.settlementQueryId).toEqual(0);
    expect(recoveredState.lastSettlementQueryId).toEqual(181);
    expect(recoveredState.lastDecisionNonce).toEqual(1);

    val retry = contract.sendAny(
        buyer.address,
        RefundExpiredFunding { operationId: 182 }.toCell(),
        { value: grams("0.1"), bounce: true },
    );
    expect(retry).toHaveSuccessfulTx({ from: contract.address, to: jettonWallet.address });
}

get fun `test expired funding refund cannot be triggered by seller or before expiry`() {
    val (contract, buyer, seller, jettonWallet) = setupEscrowWithFundingExpiry(
        blockchain.now() + 600,
    );
    val funding = TransferNotification {
        queryId: 555,
        jettonAmount: 1000000,
        transferInitiator: buyer.address,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    val funded = contract.sendAny(jettonWallet.address, funding.toCell());
    expect(funded).toHaveSuccessfulTx({ from: jettonWallet.address, to: contract.address });
    expect(contract.getEscrowState().status).toEqual(1);

    val premature = contract.sendAny(
        buyer.address,
        RefundExpiredFunding { operationId: 182 }.toCell(),
    );
    expect(premature).toHaveFailedTx({
        from: buyer.address,
        to: contract.address,
        exitCode: Errors.InvalidState,
    });

    val sellerAttempt = contract.sendAny(
        seller.address,
        RefundExpiredFunding { operationId: 183 }.toCell(),
    );
    expect(sellerAttempt).toHaveFailedTx({
        from: seller.address,
        to: contract.address,
        exitCode: Errors.NotBuyer,
    });
}
