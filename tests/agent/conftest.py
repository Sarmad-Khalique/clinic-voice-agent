from collections.abc import AsyncIterator

import httpx
import pytest

from clinic_agent.clients.tools_api import ToolsApiClient


@pytest.fixture
async def tools_api(api_app) -> AsyncIterator[ToolsApiClient]:
    """The agent's real client, talking to the real tools API in-process (no server)."""
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=api_app), base_url="http://api")
    async with ToolsApiClient(http) as client:
        yield client
