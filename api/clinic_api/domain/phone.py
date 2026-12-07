"""Callback-number rule. Plain Python; the API schema applies it to incoming requests.

The voice agent applies the same rule (clinic_agent.phone) before calling the API; the two
services share an HTTP contract, not code.
"""

import re

_FORMATTING = re.compile(r"[\s\-().]")
_PHONE = re.compile(r"\+?\d{10,15}")


def normalize_phone(raw: str) -> str | None:
    """Digits with an optional leading +, e.g. '+923001234567'; None if it isn't a phone number.

    10-15 digits covers Pakistani and US numbers with or without country code, and rejects
    dates such as 2001-01-25 (8 digits).
    """
    compact = _FORMATTING.sub("", raw)
    return compact if _PHONE.fullmatch(compact) else None
