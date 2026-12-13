"""HTTP client for the tools API. Knows HTTP and the API contract; knows nothing about LiveKit.

The models below mirror the API's responses. They are deliberately the agent's own copy:
agent and API are separate services that share a contract, not code.
"""

from datetime import date, datetime, time
from types import TracebackType
from typing import Any, Self

import httpx
from pydantic import BaseModel

from clinic_agent.config import AgentSettings

# --- contract models -----------------------------------------------------------------


class Provider(BaseModel):
    id: int
    name: str
    specialty: str


class Patient(BaseModel):
    id: int
    name: str
    dob: date
    phone: str


class Slot(BaseModel):
    id: int
    provider_id: int
    provider_name: str
    start_local: datetime


class Appointment(Slot):
    slot_id: int
    patient_id: int
    status: str


# --- errors ----------------------------------------------------------------------------


class ToolsApiError(Exception):
    """Base for every failure talking to the tools API."""


class ToolsApiUnavailable(ToolsApiError):
    """Timeout, connection failure or server error, after any retries."""


class SlotUnavailable(ToolsApiError):
    """The slot was taken (or is in the past)."""


class ToolsApiRejected(ToolsApiError):
    """The API refused the request with a business error code."""

    def __init__(self, status_code: int, code: str) -> None:
        super().__init__(f"{status_code} {code}")
        self.status_code = status_code
        self.code = code


# --- client ----------------------------------------------------------------------------


class ToolsApiClient:
    def __init__(self, http: httpx.AsyncClient, *, retries: int = 1) -> None:
        self._http = http
        self._retries = retries

    @classmethod
    def from_settings(cls, settings: AgentSettings) -> Self:
        key = settings.optional_secret("tools_api_key")
        http = httpx.AsyncClient(
            base_url=settings.api_base_url,
            timeout=settings.api_timeout_seconds,
            headers={"Authorization": f"Bearer {key}"} if key else None,
        )
        return cls(http, retries=settings.api_retries)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    # --- endpoints ---------------------------------------------------------------------

    async def list_providers(self) -> list[Provider]:
        response = await self._request("GET", "/providers", retry=True)
        return [Provider.model_validate(p) for p in self._ok(response)]

    async def find_patient(self, *, name: str, dob: date) -> Patient | None:
        response = await self._request(
            "GET", "/patients/lookup", params={"name": name, "dob": dob.isoformat()}, retry=True
        )
        if response.status_code == 404:
            return None
        return Patient.model_validate(self._ok(response))

    async def available_slots(
        self,
        *,
        start_date: date,
        end_date: date,
        provider_id: int | None = None,
        earliest: time | None = None,
        latest: time | None = None,
    ) -> list[Slot]:
        params: dict[str, Any] = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "provider_id": provider_id,
            "earliest": earliest.isoformat("minutes") if earliest else None,
            "latest": latest.isoformat("minutes") if latest else None,
        }
        response = await self._request(
            "GET",
            "/slots/available",
            params={k: v for k, v in params.items() if v is not None},
            retry=True,
        )
        return [Slot.model_validate(s) for s in self._ok(response)]

    async def book(self, *, patient_id: int, slot_id: int, idempotency_key: str) -> Appointment:
        # Safe to retry: the API returns the same appointment for the same key.
        response = await self._request(
            "POST",
            "/appointments",
            json={"patient_id": patient_id, "slot_id": slot_id, "idempotency_key": idempotency_key},
            retry=True,
        )
        if response.status_code == 409:
            raise SlotUnavailable()
        return Appointment.model_validate(self._ok(response))

    async def take_message(
        self,
        *,
        name: str,
        phone: str,
        note: str,
        call_id: int | None = None,
        patient_id: int | None = None,
    ) -> int:
        body = {
            "name": name,
            "phone": phone,
            "note": note,
            "call_id": call_id,
            "patient_id": patient_id,
        }
        # Not idempotent: a retry could store the message twice.
        response = await self._request("POST", "/messages", json=body, retry=False)
        return int(self._ok(response)["id"])

    async def start_call(
        self, *, from_number: str | None = None, to_number: str | None = None
    ) -> int:
        response = await self._request(
            "POST",
            "/calls",
            json={"from_number": from_number, "to_number": to_number},
            retry=False,
        )
        return int(self._ok(response)["id"])

    async def log_turn(
        self,
        *,
        call_id: int,
        role: str,
        text: str,
        e2e_latency_ms: int | None = None,
        llm_ttft_ms: int | None = None,
        tts_ttfb_ms: int | None = None,
    ) -> None:
        body = {
            "role": role,
            "text": text,
            "e2e_latency_ms": e2e_latency_ms,
            "llm_ttft_ms": llm_ttft_ms,
            "tts_ttfb_ms": tts_ttfb_ms,
        }
        # Not idempotent: a retry could store the turn twice.
        response = await self._request("POST", f"/calls/{call_id}/turns", json=body, retry=False)
        self._ok(response)

    async def end_call(self, *, call_id: int, outcome: str) -> None:
        # Setting the same outcome twice is harmless, so retrying is safe.
        response = await self._request(
            "POST", f"/calls/{call_id}/end", json={"outcome": outcome}, retry=True
        )
        self._ok(response)

    # --- plumbing ----------------------------------------------------------------------

    async def _request(
        self, method: str, path: str, *, retry: bool, **kwargs: Any
    ) -> httpx.Response:
        """Send a request, retrying transport failures and 5xx only when `retry` is set."""
        attempts = 1 + (self._retries if retry else 0)
        last_error: Exception | None = None
        for _ in range(attempts):
            try:
                response = await self._http.request(method, path, **kwargs)
            except httpx.TransportError as exc:  # timeouts, connection errors
                last_error = exc
                continue
            if response.status_code >= 500:
                last_error = httpx.HTTPStatusError(
                    "server error", request=response.request, response=response
                )
                continue
            return response
        raise ToolsApiUnavailable(
            f"{method} {path} failed after {attempts} attempt(s)"
        ) from last_error

    @staticmethod
    def _ok(response: httpx.Response) -> Any:
        if response.is_success:
            return response.json()
        try:
            code = response.json().get("detail", "unknown")
        except ValueError:
            code = "unknown"
        raise ToolsApiRejected(response.status_code, str(code))
