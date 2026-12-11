from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Iterable


def _address(value: Any) -> str | None:
    if isinstance(value, dict):
        for key in ("address", "raw_form", "value"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        return None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _identifier(value: Any) -> str | None:
    if isinstance(value, dict):
        for key in ("hash", "id", "value"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                normalized = candidate.strip().lower()
                return normalized[2:] if normalized.startswith("0x") else normalized
        return None
    if isinstance(value, str) and value.strip():
        normalized = value.strip().lower()
        return normalized[2:] if normalized.startswith("0x") else normalized
    return None


def _integer_amount(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not amount.is_finite() or amount != amount.to_integral_value():
        return None
    return int(amount)


def find_matching_jetton_settlement(
    operations: Iterable[dict[str, Any]],
    *,
    jetton_master: str,
    source_addresses: set[str],
    destination_addresses: set[str],
    amount: int,
    query_id: int,
) -> dict[str, Any] | None:
    """Find an exact recipient-side Jetton transfer; never trust a UI action summary."""
    expected_master = _address(jetton_master)
    expected_sources = {_address(value) for value in source_addresses}
    expected_destinations = {_address(value) for value in destination_addresses}
    expected_sources.discard(None)
    expected_destinations.discard(None)

    if not expected_master or not expected_sources or not expected_destinations:
        return None
    if amount <= 0 or query_id <= 0:
        return None

    match: dict[str, Any] | None = None
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("operation") != "transfer":
            continue

        master_value = operation.get("jetton_master")
        if master_value is None:
            master_value = operation.get("jetton")
        if isinstance(master_value, dict):
            master_value = master_value.get("address")

        source = _address(operation.get("source"))
        destination = _address(operation.get("destination"))
        operation_amount = _integer_amount(operation.get("amount"))
        raw_query_id = operation.get("query_id")
        # bool is an int subclass in Python; accepting True as query_id=1
        # would make malformed provider data eligible for a settlement match.
        if isinstance(raw_query_id, bool) or not isinstance(raw_query_id, (int, str)):
            continue
        if isinstance(raw_query_id, str) and not raw_query_id.isdecimal():
            continue
        try:
            operation_query_id = int(raw_query_id)
        except (TypeError, ValueError, OverflowError):
            continue
        if operation_query_id <= 0:
            continue

        trace_id = _identifier(operation.get("trace_id"))
        tx_id = _identifier(operation.get("tx_id") or operation.get("transaction_hash"))

        if (
            _address(master_value) == expected_master
            and source in expected_sources
            and destination in expected_destinations
            and operation_amount == amount
            and operation_query_id == query_id
            and trace_id
            and tx_id
        ):
            if match is not None:
                return None
            match = operation

    return match


def verify_escrow_settlement(
    trace: dict[str, Any],
    operations: Iterable[dict[str, Any]],
    *,
    expected_trace_id: str,
    required_accounts: set[str],
    jetton_master: str,
    source_addresses: set[str],
    destination_addresses: set[str],
    amount: int,
    query_id: int,
) -> dict[str, Any] | None:
    """Verify one exact Jetton settlement inside a complete successful TON trace.

    The operation must belong to the requested trace, match the expected token,
    sender, recipient, atomic amount and query ID, and be unique. The enclosing
    trace must also be finalized, bounce-free and contain every required account.
    """
    expected_id = _identifier(expected_trace_id)
    if not expected_id:
        return None
    if not verify_finalized_settlement_trace(
        trace,
        expected_trace_id=expected_id,
        required_accounts=required_accounts,
    ):
        return None

    matching_trace_operations = (
        operation
        for operation in operations
        if isinstance(operation, dict)
        and _identifier(operation.get("trace_id")) == expected_id
    )
    return find_matching_jetton_settlement(
        matching_trace_operations,
        jetton_master=jetton_master,
        source_addresses=source_addresses,
        destination_addresses=destination_addresses,
        amount=amount,
        query_id=query_id,
    )


def _transaction_from_trace(trace: dict[str, Any]) -> dict[str, Any] | None:
    transaction = trace.get("transaction")
    if isinstance(transaction, dict):
        return transaction
    # Some TONAPI-compatible trace responses flatten the root transaction.
    if "success" in trace and ("in_msg" in trace or "out_msgs" in trace):
        return trace
    return None


def _transaction_account(transaction: dict[str, Any]) -> str | None:
    account = transaction.get("account") or transaction.get("account_id")
    if account is None and isinstance(transaction.get("transaction_id"), dict):
        account = transaction["transaction_id"].get("account")
    return _address(account)


def _successful_transaction(transaction: dict[str, Any]) -> bool:
    if transaction.get("success") is not True:
        return False
    if transaction.get("aborted") is True or transaction.get("emulated") is True:
        return False
    if transaction.get("bounce_phase") not in (None, False):
        return False

    incoming = transaction.get("in_msg")
    if isinstance(incoming, dict) and incoming.get("bounced") is True:
        return False

    compute = transaction.get("compute_phase")
    if isinstance(compute, dict) and compute.get("success") is not True:
        return False

    action = transaction.get("action_phase")
    if isinstance(action, dict) and action.get("success") is not True:
        return False

    return True


def verify_finalized_settlement_trace(
    trace: dict[str, Any],
    *,
    expected_trace_id: str,
    required_accounts: set[str],
) -> bool:
    """Fail closed unless the raw TONAPI trace is complete and bounce-free."""
    if not isinstance(trace, dict):
        return False

    expected_id = _identifier(expected_trace_id)
    returned_id = _identifier(trace.get("trace_id") or trace.get("id") or trace.get("hash"))
    if not expected_id or not returned_id or returned_id != expected_id:
        return False
    if trace.get("emulated") is True or trace.get("in_progress") is True:
        return False

    required = {_address(value) for value in required_accounts}
    required.discard(None)
    if not required:
        return False

    seen_accounts: set[str] = set()
    visited = 0

    def contains_required_account(node: Any) -> bool:
        if not isinstance(node, dict):
            return False
        transaction = _transaction_from_trace(node)
        if transaction is not None and _transaction_account(transaction) in required:
            return True
        children = node.get("children", [])
        if not isinstance(children, list):
            return False
        return any(contains_required_account(child) for child in children)

    def visit(node: dict[str, Any]) -> bool:
        nonlocal visited
        if not isinstance(node, dict):
            return False
        if node.get("emulated") is True or node.get("in_progress") is True:
            return False

        transaction = _transaction_from_trace(node)
        if transaction is None or not _successful_transaction(transaction):
            return False

        outgoing = node.get("out_msgs")
        if outgoing is None:
            outgoing = transaction.get("out_msgs")
        if not isinstance(outgoing, list):
            return False

        children = node.get("children", [])
        if not isinstance(children, list):
            return False
        # Ignore optional notification branches that do not contain a required
        # escrow/Jetton-wallet account. Their failure cannot undo recipient credit.
        relevant_children = [child for child in children if contains_required_account(child)]

        child_links: set[tuple[str, str]] = set()
        for child in relevant_children:
            child_transaction = _transaction_from_trace(child)
            if child_transaction is None:
                return False
            child_account = _transaction_account(child_transaction)
            incoming = child_transaction.get("in_msg")
            if not isinstance(incoming, dict):
                return False
            incoming_hash = _identifier(incoming.get("hash") or incoming.get("id"))
            if not incoming_hash or not child_account:
                return False
            matching_messages = [
                message
                for message in outgoing
                if isinstance(message, dict)
                and message.get("msg_type") == "int_msg"
                and _identifier(message.get("hash") or message.get("id")) == incoming_hash
            ]
            if len(matching_messages) != 1:
                return False
            destination = _address(matching_messages[0].get("destination"))
            if destination != child_account:
                return False
            child_links.add((incoming_hash, child_account))

        # A required-account outbound message without its exact child transaction
        # is still pending/incomplete and must never count as a settlement.
        for message in outgoing:
            if not isinstance(message, dict) or message.get("msg_type") != "int_msg":
                continue
            destination = _address(message.get("destination"))
            if destination in required:
                message_hash = _identifier(message.get("hash") or message.get("id"))
                if not message_hash or (message_hash, destination) not in child_links:
                    return False

        account = _transaction_account(transaction)
        if account:
            seen_accounts.add(account)

        visited += 1
        return all(visit(child) for child in relevant_children)

    if not visit(trace) or visited == 0:
        return False
    return required.issubset(seen_accounts)
