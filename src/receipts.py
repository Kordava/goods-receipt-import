"""Normalize records from the two synthetic receipt suppliers."""

import json


FIELDS = {
    "harbor": ("receipt", "item", "quantity"),
    "ridge": ("ref", "sku", "units"),
}
MAX_QUANTITY = 2**63 - 1


def _text_field(value: object, name: str) -> str:
    """Return a trimmed, nonempty printable field from a supplier payload."""
    if isinstance(value, str):
        value = value.strip()
        if value and value.isprintable():
            return value
    raise ValueError(f"invalid {name}")


def normalize(supplier: str, payload: str) -> tuple[str, str, int]:
    """Read the supplier's fields and return normalized receipt details or a rejection."""
    if supplier not in FIELDS:
        raise ValueError("unknown supplier")
    try:
        data = json.loads(payload)
    except (ValueError, RecursionError):
        raise ValueError("invalid payload") from None
    if not isinstance(data, dict):
        raise ValueError("invalid payload")

    receipt_key, item_key, quantity_key = FIELDS[supplier]
    receipt = _text_field(data.get(receipt_key), "receipt number")
    item = _text_field(data.get(item_key), "item")

    quantity = data.get(quantity_key)
    if supplier == "ridge":
        if not isinstance(quantity, str) or not quantity.isascii() or not quantity.isdecimal():
            raise ValueError("invalid quantity")
        digits = quantity.lstrip("0")
        if not 1 <= len(digits) <= 19:
            raise ValueError("invalid quantity")
        quantity = int(digits)
    if type(quantity) is not int or not 1 <= quantity <= MAX_QUANTITY:
        raise ValueError("invalid quantity")

    return receipt, item, quantity
