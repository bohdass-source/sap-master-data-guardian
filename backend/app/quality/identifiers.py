"""Syntax of market identifiers.

Source for the MaLo-ID: BDEW Anwendungshilfe "Identifikatoren in der Marktkommunikation" V1.3,
chapters 3.2 and 9.1. The same rules apply to Strom and Gas. No check digit is documented for the
MeLo-ID, so none is verified there.
"""

import re
from typing import TypeGuard

_MALO_ID = re.compile(r"[1-9][0-9]{10}")


def has_malo_format(value: object) -> TypeGuard[str]:
    """Exactly 11 ASCII digits, the first one not 0."""
    return isinstance(value, str) and _MALO_ID.fullmatch(value) is not None


def malo_check_digit_ok(value: str) -> bool:
    """Compare digit 11 with the check digit of the first ten digits.

    Expects a value that passed `has_malo_format`. A correct digit shows that the number is well
    formed. It does not show that the number was issued or belongs to this market location.
    """
    digits = [int(c) for c in value]
    total = sum(digits[0:10:2]) + 2 * sum(digits[1:10:2])  # positions 1,3,5,7,9 and 2,4,6,8,10
    return digits[10] == (10 - total % 10) % 10
