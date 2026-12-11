import "@acton/env"
import "@acton/io"
import "@acton/emulation/network"
import "@acton/emulation/scripts"

import "../contracts/OneStopEscrow"
import "../contracts/storage"
import "../wrappers/OneStopEscrow.gen"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/Multisig.gen"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/utils"

fun main() {
    val deployer = scripts.wallet("deployer");
    val buyerAddress: address? = env("ESCROW_BUYER_ADDRESS");
    val sellerAddress: address? = env("ESCROW_SELLER_ADDRESS");
    val resolverAddress: address? = env("MSIG_ADDRESS");
    val usdtMaster: address? = env("USDT_MASTER_ADDRESS");
    val arbiter0: address? = env("ARBITER_1_ADDRESS");
    val arbiter1: address? = env("ARBITER_2_ADDRESS");
    val arbiter2: address? = env("ARBITER_3_ADDRESS");
    val dealId: int = env("ESCROW_DEAL_ID") ?? 1;
    val amountAtomic: int = env("ESCROW_AMOUNT_ATOMIC") ?? 25000000;
    val fundingQueryId: int = env("ESCROW_FUNDING_QUERY_ID") ?? 1;
    val fundingExpiresAt: int = env("ESCROW_FUNDING_EXPIRES_AT") ?? 0;

    if (
        resolverAddress == null || usdtMaster == null || buyerAddress == null ||
        sellerAddress == null ||
        arbiter0 == null ||
        arbiter1 == null ||
        arbiter2 == null
    ) {
        println("Set MSIG_ADDRESS, USDT_MASTER_ADDRESS, ESCROW_BUYER_ADDRESS and ESCROW_SELLER_ADDRESS.");
        return;
    }
    assert (amountAtomic > 0) throw 8010;
    assert (fundingQueryId > 0) throw 8011;
    assert (fundingExpiresAt > blockchain.now()) throw 8024;

    // Reconstruct the expected Multisig StateInit from the configured public
    // signers and this deployer/proposer. This binds the resolver address to the
    // pinned contract code and the intended 2-of-3 signer set.
    assert (arbiter0 != arbiter1) throw 8005;
    assert (arbiter0 != arbiter2) throw 8006;
    assert (arbiter1 != arbiter2) throw 8007;
    var signers = array<address> [];
    signers.push(arbiter0);
    signers.push(arbiter1);
    signers.push(arbiter2);
    var proposers = array<address> [];
    proposers.push(deployer.address);
    val expectedResolver = Multisig.fromConfig(2, signers, proposers, false);
    assert (expectedResolver.address == resolverAddress) throw 8008;

    // Refuse a resolver that is not the intended 2-of-3 / three-signer instance.
    val resolver = Multisig.fromAddress(resolverAddress);
    if (!scripts.isContractDeployed(resolver.address)) {
        println("Resolver multisig is not deployed: {}", resolver.address);
        return;
    }
    val resolverData = resolver.getData();
    assert (resolverData.threshold == 2) throw 8012;
    val resolverSigners = resolverData.signersMap();
    var resolverSignerCount = 0;
    var resolverSignerItem = resolverSigners.findFirst();
    while (resolverSignerItem.isFound) {
        resolverSignerCount += 1;
        resolverSignerItem = resolverSigners.iterateNext(resolverSignerItem);
    }
    assert (resolverSignerCount == 3) throw 8013;

    // expectedJettonWallet is intentionally null in StateInit. The escrow's
    // address must exist before the USDT master can derive its Jetton wallet.
    val escrow = OneStopEscrow.fromStorage(EscrowStorage {
        dealId: dealId as uint256,
        parties: EscrowParties { buyerAddress, sellerAddress }.toCell(),
        expectedAmount: amountAtomic as coins,
        fundingQueryId: fundingQueryId as uint64,
        fundingExpiresAt: fundingExpiresAt as uint32,
        fundedQueryId: 0,
        status: 0,
        disputeReasonCode: 0,
        disputeOpenedBy: null,
        configuration: EscrowConfigStorage {
            configuratorAddress: deployer.address,
            expectedJettonWallet: null,
            resolverAddress,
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

    if (!scripts.isContractDeployed(escrow.address)) {
        val deployResult = escrow.deploy(
            deployer.address,
            { value: grams("1"), bounce: false },
        );
        if (deployResult.waitForFirstTransaction() == null) {
            println("Escrow deployment was not confirmed");
            return;
        }
    }

    // This getter call is made after escrow address calculation/deployment;
    // it cannot be part of the StateInit because of the address dependency.
    val jettonWalletAddress: address = net.runGetMethod(
        usdtMaster,
        "get_wallet_address",
        [escrow.address],
    );
    val state = escrow.getEscrowState();
    assert (state.dealId == (dealId as uint256)) throw 8014;
    assert (state.buyerAddress == buyerAddress) throw 8015;
    assert (state.sellerAddress == sellerAddress) throw 8016;
    assert (state.expectedAmount == (amountAtomic as coins)) throw 8017;
    assert (state.fundingQueryId == (fundingQueryId as uint64)) throw 8018;
    assert (state.fundingExpiresAt == (fundingExpiresAt as uint32)) throw 8025;
    assert (state.resolverAddress == resolverAddress) throw 8019;
    assert (state.configuratorAddress == deployer.address) throw 8020;

    if (state.expectedJettonWallet == null) {
        val configureResult = escrow.sendAny(
            deployer.address,
            ConfigureJettonWallet { jettonWalletAddress }.toCell(),
            { value: grams("0.05"), bounce: true },
        );
        if (configureResult.waitForFirstTransaction() == null) {
            println("Escrow deployed, but Jetton wallet configuration was not confirmed.");
            println("ESCROW_ADDRESS={}", escrow.address);
            return;
        }
    } else {
        assert (state.expectedJettonWallet == jettonWalletAddress) throw 8021;
    }

    val finalState = escrow.getEscrowState();
    assert (finalState.expectedJettonWallet != null) throw 8022;
    assert (finalState.expectedJettonWallet == jettonWalletAddress) throw 8023;
    println("ESCROW_ADDRESS={}", escrow.address);
    println("ESCROW_JETTON_WALLET={}", jettonWalletAddress);
    println("ESCROW_RESOLVER={}", resolverAddress);
    println("ESCROW_FUNDING_EXPIRES_AT={}", fundingExpiresAt);
    println("ESCROW_CONFIGURATOR={}", deployer.address);
    println("Escrow is configured and awaiting funding. Do not use real funds before testnet validation and audit.");
}
