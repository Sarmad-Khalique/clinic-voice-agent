"""Shared-secret auth: the agent is the API's only client, so one key is enough for now."""

import secrets
from typing import Annotated

from fastapi import Header, HTTPException, status

from clinic_api.api.dependencies import SettingsDep


def require_api_key(
    settings: SettingsDep, authorization: Annotated[str | None, Header()] = None
) -> None:
    if settings.tools_api_key is None:
        return  # local development: no key configured
    expected = f"Bearer {settings.tools_api_key.get_secret_value()}"
    # compare_digest takes the same time however much of the key matches, so response
    # timing can't be used to guess it character by character.
    if not secrets.compare_digest((authorization or "").encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="unauthorized",
            headers={"WWW-Authenticate": "Bearer"},
        )
