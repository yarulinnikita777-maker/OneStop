struct TestRejectingJettonWalletStorage {
    buyerAddress: address
}

struct (0x4d4f434b) MockFundEscrow {
    escrowAddress: address
    queryId: uint64
    amount: coins
}

struct (0x7362d09c) MockTransferNotification {
    queryId: uint64
    jettonAmount: coins
    transferInitiator: address?
    forwardPayload: RemainingBitsAndRefs
}

type MockAllowedMessage = MockFundEscrow

contract TestRejectingJettonWallet {
    storage: TestRejectingJettonWalletStorage
    incomingMessages: MockAllowedMessage
}

fun TestRejectingJettonWalletStorage.load(): TestRejectingJettonWalletStorage {
    return TestRejectingJettonWalletStorage.fromCell(contract.getData());
}

fun TestRejectingJettonWalletStorage.save(self) {
    contract.setData(self.toCell());
}

fun onInternalMessage(in: InMessage) {
    if (in.body.isEmpty()) {
        return;
    }
    val msg = lazy MockAllowedMessage.fromSlice(in.body);
    val storage = lazy TestRejectingJettonWalletStorage.load();
    assert (in.senderAddress == storage.buyerAddress) throw 9001;

    val notification = MockTransferNotification {
        queryId: msg.queryId,
        jettonAmount: msg.amount,
        transferInitiator: in.senderAddress,
        forwardPayload: beginCell().endCell().beginParse(),
    };
    createMessage({
        bounce: false,
        dest: msg.escrowAddress,
        value: grams("0.05"),
        body: notification,
    }).send(SEND_MODE_CARRY_ALL_REMAINING_MESSAGE_VALUE);
}
