"""Minimal ABI fragments: only the events and view functions this project uses.

Event topics are derived from these definitions (keccak of the signature),
never pasted in as hex constants.
"""

from eth_typing import ABIEvent, ABIFunction
from eth_utils.abi import event_abi_to_log_topic


def _event(name: str, inputs: list[tuple[str, str, bool]]) -> ABIEvent:
    return {
        "type": "event",
        "name": name,
        "anonymous": False,
        "inputs": [{"name": arg, "type": typ, "indexed": indexed} for arg, typ, indexed in inputs],
    }


def _view(name: str, output_type: str) -> ABIFunction:
    return {
        "type": "function",
        "name": name,
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": output_type}],
    }


DEPOSIT_EVENT = _event(
    "Deposit",
    [
        ("sender", "address", True),
        ("owner", "address", True),
        ("assets", "uint256", False),
        ("shares", "uint256", False),
    ],
)

WITHDRAW_EVENT = _event(
    "Withdraw",
    [
        ("sender", "address", True),
        ("receiver", "address", True),
        ("owner", "address", True),
        ("assets", "uint256", False),
        ("shares", "uint256", False),
    ],
)

TRANSFER_EVENT = _event(
    "Transfer",
    [
        ("from", "address", True),
        ("to", "address", True),
        ("value", "uint256", False),
    ],
)

EVENTS_ABI: list[ABIEvent] = [DEPOSIT_EVENT, WITHDRAW_EVENT, TRANSFER_EVENT]

# View functions used on either the vault or its asset. ERC-20 metadata
# functions share signatures, so one ABI serves both contracts.
VIEW_FUNCTIONS_ABI: list[ABIFunction] = [
    _view("name", "string"),
    _view("symbol", "string"),
    _view("decimals", "uint8"),
    _view("asset", "address"),  # ERC-4626
    _view("MORPHO", "address"),  # MetaMorpho only: the Morpho Blue core contract
]

DEPOSIT_TOPIC: bytes = event_abi_to_log_topic(DEPOSIT_EVENT)
