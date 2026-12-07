"""Callback-number check for the agent. Plain Python.

The tools API applies the same rule (clinic_api.domain.phone); the services share an HTTP
contract, not code. The agent checks first so it can ask the caller again instead of failing.
"""

import re

_FORMATTING = re.compile(r"[\s\-().]")
_PHONE = re.compile(r"\+?\d{10,15}")


def normalize_phone(raw: str) -> str | None:
    """Digits with an optional leading +, e.g. '+923001234567'; None if it isn't a phone number.

    10-15 digits covers Pakistani and US numbers with or without country code, and rejects
    dates such as 2001-01-25 (8 digits) that an LLM might put in a phone field.
    """
    compact = _FORMATTING.sub("", raw)
    return compact if _PHONE.fullmatch(compact) else None
