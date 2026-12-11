// OneStop Auction escrow — settlement-initiation prototype.
// NOT SAFE TO DEPLOY: backend verifier/recovery wiring, full testnet acceptance,
// and independent security review remain incomplete.
// Production must remain disabled until the complete audited release is delivered.

import "storage"

contract OneStopEscrow {
    author: "OneStop Auction"
    version: "0.4.0-funding-expiry-prototype"
    description: "Per-deal USDT Jetton escrow with guarded settlement initiation"
    incomingMessages: AllowedMessage
    storage: EscrowStorage
}

type AllowedMessage =
    | TransferNotification
    | OpenDispute
    | ConfirmReceived
    | RefundExpiredFunding
    | RequestCancellation
    | AcceptCancellation
    | ResolverDecision
    | ResolverSettlementFailure
    | ConfigureJettonWallet

struct (0x7362d09c) TransferNotification {
    queryId: uint64
    jettonAmount: coins
    transferInitiator: address?
    forwardPayload: RemainingBitsAndRefs
}

struct (0x4f534301) OpenDispute {
    reasonCode: uint16
}

struct (0x4f534302) ConfirmReceived {
    operationId: uint64
}

struct (0x4f534308) RefundExpiredFunding {
    operationId: uint64
}

struct (0x4f534303) RequestCancellation {}

struct (0x4f534304) AcceptCancellation {
    operationId: uint64
}

struct (0x4f534306) ConfigureJettonWallet {
    jettonWalletAddress: address
}

struct (0x4f534305) ResolverDecision {
    dealId: uint256
    operationId: uint64
    action: uint8
    amount: coins
    recipient: address
    nonce: uint64
    expiresAt: uint32
}

// Resolver-multisig-only recovery after an independent verifier proves that
// the downstream Jetton transfer failed and the tokens remain in escrow.
struct (0x4f534307) ResolverSettlementFailure {
    dealId: uint256
    operationId: uint64
    nonce: uint64
    expiresAt: uint32
}

// TEP-74 transfer request sent to the escrow's own Jetton wallet.
struct (0x0f8a7ea5) JettonTransferRequest {
    queryId: uint64
    jettonAmount: coins
    transferRecipient: address
    sendExcessesTo: address?
    customPayload: cell?
    forwardTonAmount: coins
    forwardPayload: RemainingBitsAndRefs
}

// A bounced TEP-74 transfer request preserves its opcode and query ID.
struct (0x0f8a7ea5) JettonTransferBounce {
    queryId: uint64
}

const ACTION_RELEASE = 1
const ACTION_REFUND = 2
const STATUS_PAYOUT_PENDING = 3
const STATUS_REFUND_PENDING = 4
const STATUS_EXPIRED_FUNDED = 5

fun beginSettlement(
    mutate storage: EscrowStorage,
    mutate settlement: EscrowSettlementStorage,
    recipient: address,
    action: uint8,
    originStatus: uint8,
    operationId: uint64,
) {
    assert (operationId != 0) throw Errors.InvalidOperationId;
    assert (operationId != settlement.lastSettlementQueryId) throw Errors.ReplayedOperation;

    val config = lazy storage.configuration.load();
    assert (config.expectedJettonWallet != null) throw Errors.WalletNotConfigured;
    storage.status = action == ACTION_RELEASE ? STATUS_PAYOUT_PENDING : STATUS_REFUND_PENDING;
    settlement.settlementQueryId = operationId;
    settlement.lastSettlementQueryId = operationId;
    settlement.settlementAction = action;
    settlement.settlementOriginStatus = originStatus;
    storage.settlement = settlement.toCell();
    storage.save();

    // The Jetton wallet executes an asynchronous TEP-74 transfer. The escrow
    // deliberately remains *_PENDING until an independent backend verifier
    // confirms the recipient-side transaction chain.
    val transferMsg = createMessage({
        bounce: BounceMode.Only256BitsOfBody,
        dest: config.expectedJettonWallet,
        value: 0,
        body: JettonTransferRequest {
            queryId: operationId,
            jettonAmount: storage.expectedAmount,
            transferRecipient: recipient,
            sendExcessesTo: contract.getAddress(),
            customPayload: null,
            forwardTonAmount: 1,
            forwardPayload: beginCell().endCell().beginParse(),
        },
    });
    transferMsg.send(
        SEND_MODE_CARRY_ALL_REMAINING_MESSAGE_VALUE | SEND_MODE_BOUNCE_ON_ACTION_FAIL,
    );
}

fun onBouncedMessage(in: InMessageBounced) {
    in.bouncedBody.skipBouncedPrefix();
    val bounced = lazy JettonTransferBounce.fromSlice(in.bouncedBody);
    var storage = lazy EscrowStorage.load();
    var settlement = lazy storage.settlement.load();
    val config = lazy storage.configuration.load();

    // Only the initial request bounce from our configured Jetton wallet proves
    // that the transfer request itself was rejected. A downstream recipient
    // failure is not inferred here and must be reconciled by the backend.
    if (config.expectedJettonWallet == null) {
        return;
    }
    if (in.senderAddress != config.expectedJettonWallet) {
        return;
    }
    if (storage.status != STATUS_PAYOUT_PENDING && storage.status != STATUS_REFUND_PENDING) {
        return;
    }
    if (bounced.queryId != settlement.settlementQueryId) {
        return;
    }

    storage.status = settlement.settlementOriginStatus;
    settlement.settlementQueryId = 0;
    settlement.settlementAction = 0;
    settlement.settlementOriginStatus = 0;
    storage.settlement = settlement.toCell();
    storage.save();
}

fun onInternalMessage(in: InMessage) {
    val msg = lazy AllowedMessage.fromSlice(in.body);

    match (msg) {
        TransferNotification => {
            var storage = lazy EscrowStorage.load();

            // The configurator sets this once after deployment, using the
            // allowlisted USDT master's get_wallet_address(owner) result.
            val parties = lazy storage.parties.load();
            val config = lazy storage.configuration.load();
            assert (config.expectedJettonWallet != null) throw Errors.WalletNotConfigured;
            assert (in.senderAddress == config.expectedJettonWallet) throw Errors.WrongJettonWallet;
            assert (msg.jettonAmount == storage.expectedAmount) throw Errors.WrongAmount;
            assert (msg.transferInitiator != null) throw Errors.MissingInitiator;
            assert (msg.transferInitiator == parties.buyerAddress) throw Errors.WrongBuyer;
            assert (msg.queryId == storage.fundingQueryId) throw Errors.WrongQueryId;
            assert (storage.status == STATUS_AWAITING_FUNDING) throw Errors.InvalidState;

            storage.status = blockchain.now() > storage.fundingExpiresAt
                ? STATUS_EXPIRED_FUNDED
                : STATUS_FUNDED;
            storage.fundedQueryId = msg.queryId;
            storage.save();
        }

        OpenDispute => {
            var storage = lazy EscrowStorage.load();
            val parties = lazy storage.parties.load();
            assert (
                in.senderAddress == parties.buyerAddress ||
                in.senderAddress == parties.sellerAddress
            ) throw Errors.NotParticipant;
            assert (storage.status == STATUS_FUNDED) throw Errors.InvalidState;

            storage.status = STATUS_DISPUTED;
            storage.disputeReasonCode = msg.reasonCode;
            storage.disputeOpenedBy = in.senderAddress;
            storage.save();
        }

        ConfigureJettonWallet => {
            var storage = lazy EscrowStorage.load();
            var config = lazy storage.configuration.load();
            assert (in.senderAddress == config.configuratorAddress) throw Errors.NotConfigurator;
            assert (storage.status == STATUS_AWAITING_FUNDING) throw Errors.InvalidState;
            assert (config.expectedJettonWallet == null) throw Errors.WalletAlreadyConfigured;
            config.expectedJettonWallet = msg.jettonWalletAddress;
            storage.configuration = config.toCell();
            storage.save();
        }

        ConfirmReceived => {
            var storage = lazy EscrowStorage.load();
            var settlement = lazy storage.settlement.load();
            val parties = lazy storage.parties.load();
            assert (in.senderAddress == parties.buyerAddress) throw Errors.NotBuyer;
            assert (storage.status == STATUS_FUNDED) throw Errors.InvalidState;
            assert (settlement.cancellationRequestedBy == null) throw Errors.CancellationPending;
            beginSettlement(
                mutate storage,
                mutate settlement,
                parties.sellerAddress,
                ACTION_RELEASE,
                STATUS_FUNDED,
                msg.operationId,
            );
        }

        RefundExpiredFunding => {
            var storage = lazy EscrowStorage.load();
            var settlement = lazy storage.settlement.load();
            val parties = lazy storage.parties.load();
            assert (in.senderAddress == parties.buyerAddress) throw Errors.NotBuyer;
            assert (storage.status == STATUS_EXPIRED_FUNDED) throw Errors.InvalidState;
            assert (blockchain.now() > storage.fundingExpiresAt) throw Errors.InvalidState;
            assert (settlement.settlementQueryId == 0) throw Errors.InvalidState;
            beginSettlement(
                mutate storage,
                mutate settlement,
                parties.buyerAddress,
                ACTION_REFUND,
                STATUS_EXPIRED_FUNDED,
                msg.operationId,
            );
        }

        RequestCancellation => {
            var storage = lazy EscrowStorage.load();
            var settlement = lazy storage.settlement.load();
            val parties = lazy storage.parties.load();
            assert (
                in.senderAddress == parties.buyerAddress ||
                in.senderAddress == parties.sellerAddress
            ) throw Errors.NotParticipant;
            assert (storage.status == STATUS_FUNDED) throw Errors.InvalidState;
            assert (settlement.cancellationRequestedBy == null) throw Errors.CancellationPending;
            settlement.cancellationRequestedBy = in.senderAddress;
            storage.settlement = settlement.toCell();
            storage.save();
        }

        AcceptCancellation => {
            var storage = lazy EscrowStorage.load();
            var settlement = lazy storage.settlement.load();
            val parties = lazy storage.parties.load();
            assert (
                in.senderAddress == parties.buyerAddress ||
                in.senderAddress == parties.sellerAddress
            ) throw Errors.NotParticipant;
            assert (storage.status == STATUS_FUNDED) throw Errors.InvalidState;
            assert (settlement.cancellationRequestedBy != null) throw Errors.NoCancellation;
            assert (
                in.senderAddress != settlement.cancellationRequestedBy
            ) throw Errors.CancellationRequester;
            beginSettlement(
                mutate storage,
                mutate settlement,
                parties.buyerAddress,
                ACTION_REFUND,
                STATUS_FUNDED,
                msg.operationId,
            );
        }

        ResolverDecision => {
            var storage = lazy EscrowStorage.load();
            var settlement = lazy storage.settlement.load();
            val config = lazy storage.configuration.load();
            val parties = lazy storage.parties.load();
            assert (in.senderAddress == config.resolverAddress) throw Errors.WrongResolver;
            assert (storage.status == STATUS_DISPUTED) throw Errors.InvalidState;
            assert (msg.dealId == storage.dealId) throw Errors.WrongDeal;
            assert (msg.amount == storage.expectedAmount) throw Errors.WrongAmount;
            assert (msg.nonce > settlement.lastDecisionNonce) throw Errors.ReplayedDecision;
            assert (msg.expiresAt >= blockchain.now()) throw Errors.ExpiredDecision;

            if (msg.action == ACTION_RELEASE) {
                assert (msg.recipient == parties.sellerAddress) throw Errors.WrongRecipient;
            } else {
                assert (msg.action == ACTION_REFUND) throw Errors.WrongAction;
                assert (msg.recipient == parties.buyerAddress) throw Errors.WrongRecipient;
            }
            settlement.lastDecisionNonce = msg.nonce;
            beginSettlement(
                mutate storage,
                mutate settlement,
                msg.recipient,
                msg.action,
                STATUS_DISPUTED,
                msg.operationId,
            );
        }

        ResolverSettlementFailure => {
            var storage = lazy EscrowStorage.load();
            var settlement = lazy storage.settlement.load();
            val config = lazy storage.configuration.load();

            // Only the configured 2-of-3 resolver may restore a pending
            // settlement, and only after the backend has independently
            // verified a failed downstream Jetton transfer.
            assert (in.senderAddress == config.resolverAddress) throw Errors.WrongResolver;
            assert (
                storage.status == STATUS_PAYOUT_PENDING || storage.status == STATUS_REFUND_PENDING
            ) throw Errors.InvalidState;
            assert (msg.dealId == storage.dealId) throw Errors.WrongDeal;
            assert (
                msg.operationId != 0 && msg.operationId == settlement.settlementQueryId
            ) throw Errors.WrongSettlementOperation;
            assert (msg.nonce > settlement.lastDecisionNonce) throw Errors.ReplayedDecision;
            assert (msg.expiresAt >= blockchain.now()) throw Errors.ExpiredDecision;
            assert (
                settlement.settlementOriginStatus == STATUS_FUNDED ||
                settlement.settlementOriginStatus == STATUS_DISPUTED ||
                settlement.settlementOriginStatus == STATUS_EXPIRED_FUNDED
            ) throw Errors.InvalidState;

            storage.status = settlement.settlementOriginStatus;
            settlement.lastDecisionNonce = msg.nonce;
            settlement.settlementQueryId = 0;
            settlement.settlementAction = 0;
            settlement.settlementOriginStatus = 0;
            storage.settlement = settlement.toCell();
            storage.save();
        }

        else => {
            assert (in.body.isEmpty()) throw Errors.UnknownMessage;
        }
    }
}

get fun get_escrow_state(): EscrowStateReply {
    val storage = lazy EscrowStorage.load();
    val parties = lazy storage.parties.load();
    val config = lazy storage.configuration.load();
    val settlement = lazy storage.settlement.load();
    return {
        dealId: storage.dealId,
        buyerAddress: parties.buyerAddress,
        sellerAddress: parties.sellerAddress,
        expectedAmount: storage.expectedAmount,
        fundingQueryId: storage.fundingQueryId,
        fundingExpiresAt: storage.fundingExpiresAt,
        status: storage.status,
        fundedQueryId: storage.fundedQueryId,
        disputeReasonCode: storage.disputeReasonCode,
        disputeOpenedBy: storage.disputeOpenedBy,
        configuratorAddress: config.configuratorAddress,
        expectedJettonWallet: config.expectedJettonWallet,
        resolverAddress: config.resolverAddress,
        cancellationRequestedBy: settlement.cancellationRequestedBy,
        settlementQueryId: settlement.settlementQueryId,
        lastSettlementQueryId: settlement.lastSettlementQueryId,
        settlementAction: settlement.settlementAction,
        settlementOriginStatus: settlement.settlementOriginStatus,
        lastDecisionNonce: settlement.lastDecisionNonce,
    };
}

struct EscrowStateReply {
    dealId: uint256
    buyerAddress: address
    sellerAddress: address
    expectedAmount: coins
    fundingQueryId: uint64
    fundingExpiresAt: uint32
    status: uint8
    fundedQueryId: uint64
    disputeReasonCode: uint16
    disputeOpenedBy: address?
    configuratorAddress: address
    expectedJettonWallet: address?
    resolverAddress: address
    cancellationRequestedBy: address?
    settlementQueryId: uint64
    lastSettlementQueryId: uint64
    settlementAction: uint8
    settlementOriginStatus: uint8
    lastDecisionNonce: uint64
}

const STATUS_AWAITING_FUNDING = 0
const STATUS_FUNDED = 1
const STATUS_DISPUTED = 2

enum Errors {
    WrongJettonWallet = 700
    WrongAmount = 701
    MissingInitiator = 702
    WrongBuyer = 703
    WrongQueryId = 704
    InvalidState = 705
    NotParticipant = 706
    UnknownMessage = 707
    InvalidOperationId = 708
    ReplayedOperation = 709
    NotBuyer = 710
    CancellationPending = 711
    NoCancellation = 712
    CancellationRequester = 713
    WrongResolver = 714
    WrongDeal = 715
    ReplayedDecision = 716
    ExpiredDecision = 717
    WrongRecipient = 718
    WrongAction = 719
    NotConfigurator = 720
    WalletNotConfigured = 721
    WalletAlreadyConfigured = 722
    WrongSettlementOperation = 723
}
