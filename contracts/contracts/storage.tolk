struct EscrowParties {
    buyerAddress: address
    sellerAddress: address
}

struct EscrowConfigStorage {
    configuratorAddress: address
    expectedJettonWallet: address?
    resolverAddress: address
}

struct EscrowSettlementStorage {
    cancellationRequestedBy: address?
    settlementQueryId: uint64
    lastSettlementQueryId: uint64
    settlementAction: uint8
    settlementOriginStatus: uint8
    lastDecisionNonce: uint64
}

struct EscrowRecoveryStorage {
    mismatchedTotal: coins
    recoveryOperationId: uint64
    recoveryAmount: coins
    reservedMismatchedAmount: coins
    lastRecoveryOperationId: uint64
}

struct EscrowStorage {
    dealId: uint256
    parties: Cell<EscrowParties>
    expectedAmount: coins
    fundingQueryId: uint64
    fundingExpiresAt: uint32
    fundedQueryId: uint64
    status: uint8
    disputeReasonCode: uint16
    disputeOpenedBy: address?
    configuration: Cell<EscrowConfigStorage>
    settlement: Cell<EscrowSettlementStorage>
    recovery: Cell<EscrowRecoveryStorage>
}

fun EscrowStorage.load(): EscrowStorage {
    return EscrowStorage.fromCell(contract.getData());
}

fun EscrowStorage.save(self) {
    contract.setData(self.toCell());
}
