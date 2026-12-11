import "@acton/env"
import "@acton/io"
import "@acton/emulation/network"
import "@acton/emulation/scripts"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/Multisig.gen"
import "../vendor/acton-contracts/multisig-v2.1/wrappers/utils"

fun main() {
    // The Order contract code is embedded in the Multisig build, so no
    // privileged masterchain library publication is required.
    val deployer = scripts.wallet("deployer");
    val arbiter0: address? = env("ARBITER_1_ADDRESS");
    val arbiter1: address? = env("ARBITER_2_ADDRESS");
    val arbiter2: address? = env("ARBITER_3_ADDRESS");

    if (arbiter0 == null || arbiter1 == null || arbiter2 == null) {
        println("Set ARBITER_1_ADDRESS, ARBITER_2_ADDRESS and ARBITER_3_ADDRESS.");
        return;
    }
    assert (arbiter0 != arbiter1) throw 8000;
    assert (arbiter0 != arbiter2) throw 8001;
    assert (arbiter1 != arbiter2) throw 8002;

    var signers = array<address> [];
    signers.push(arbiter0);
    signers.push(arbiter1);
    signers.push(arbiter2);

    var proposers = array<address> [];
    proposers.push(deployer.address);

    val resolver = Multisig.fromConfig(2, signers, proposers, false);
    println("Prepared 2-of-3 resolver: {}", resolver.address);

    if (!scripts.isContractDeployed(resolver.address)) {
        val result = resolver.deployWithInitBody(
            deployer.address,
            { value: grams("1"), bounce: false },
        );
        if (result.waitForFirstTransaction() == null) {
            println("Resolver deployment was not confirmed");
            return;
        }
    }

    val data = resolver.getData();
    assert (data.threshold == 2) throw 8003;
    val signerMap = data.signersMap();
    var signerCount = 0;
    var signerItem = signerMap.findFirst();
    while (signerItem.isFound) {
        signerCount += 1;
        signerItem = signerMap.iterateNext(signerItem);
    }
    assert (signerCount == 3) throw 8004;

    println("MSIG_ADDRESS={}", resolver.address);
    println("Resolver threshold: {}", data.threshold);
    println("Resolver signer count: {}", signerCount);
    println("Resolver deployer/proposer: {}", deployer.address);
}
