"""Phone-call details from LiveKit's SIP participant attributes. Plain Python (no LiveKit import).

LiveKit puts these on the caller's participant for every phone call:
    sip.phoneNumber       the caller's number (absent if the dispatch rule hides it)
    sip.trunkPhoneNumber  the number they dialled (our clinic number)
"""

from collections.abc import Mapping
from dataclasses import dataclass

CALLER_NUMBER = "sip.phoneNumber"
DIALLED_NUMBER = "sip.trunkPhoneNumber"


@dataclass(frozen=True)
class CallerInfo:
    from_number: str | None
    to_number: str | None


def caller_info(attributes: Mapping[str, str]) -> CallerInfo:
    return CallerInfo(
        from_number=attributes.get(CALLER_NUMBER) or None,
        to_number=attributes.get(DIALLED_NUMBER) or None,
    )
