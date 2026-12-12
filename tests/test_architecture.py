"""Guards the project's boundaries by inspecting imports.

Tools API (api/clinic_api):

    api  ->  services  ->  repositories  ->  models
                \\______________\\_____________> domain (errors)

    Inner layers must not depend on outer ones, and nothing below `api` may know about HTTP.

Voice agent (agent/clinic_agent):

    main, agent (LiveKit)  ->  tools/actions  ->  clients/tools_api (HTTP)
                                    \\-> state, speech, prompts, config

    Only `main.py` and `agent.py` may import LiveKit, so the logic stays testable without it.

Between services: agent and API share an HTTP contract, never code.
"""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ("fastapi", "starlette")

FORBIDDEN: dict[str, tuple[str, ...]] = {
    # --- tools API layers ---
    "api/clinic_api/domain": (
        *WEB,
        "pydantic",
        "sqlalchemy",
        "clinic_api.models",
        "clinic_api.repositories",
        "clinic_api.services",
        "clinic_api.api",
    ),
    "api/clinic_api/models": (
        *WEB,
        "clinic_api.repositories",
        "clinic_api.services",
        "clinic_api.api",
    ),
    "api/clinic_api/repositories": (*WEB, "clinic_api.services", "clinic_api.api"),
    "api/clinic_api/services": (*WEB, "clinic_api.api"),
    "api/clinic_api/api/routers": ("sqlalchemy", "clinic_api.repositories", "clinic_api.db"),
    # --- service boundaries ---
    "api/clinic_api": ("clinic_agent", "livekit"),
    "agent/clinic_agent": ("clinic_api", "sqlalchemy", *WEB),
    # --- agent layers: everything except main.py and agent.py is LiveKit-free ---
    "agent/clinic_agent/clients": ("livekit", "clinic_agent.tools", "clinic_agent.agent"),
    "agent/clinic_agent/tools": ("livekit", "httpx"),
    "agent/clinic_agent/prompts": ("livekit",),
    "agent/clinic_agent/state.py": ("livekit",),
    "agent/clinic_agent/speech.py": ("livekit",),
    "agent/clinic_agent/silence.py": ("livekit",),
    "agent/clinic_agent/fillers.py": ("livekit",),
    "agent/clinic_agent/turns.py": ("livekit",),
    "agent/clinic_agent/telephony.py": ("livekit",),
    "agent/clinic_agent/phone.py": ("livekit",),
    "agent/clinic_agent/config.py": ("livekit",),
}


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def python_files(target: Path) -> list[Path]:
    return [target] if target.is_file() else sorted(target.rglob("*.py"))


def violations(target: Path, forbidden: tuple[str, ...]) -> list[str]:
    found = []
    for path in python_files(target):
        for module in imported_modules(path):
            if any(module == f or module.startswith(f + ".") for f in forbidden):
                found.append(f"{path.relative_to(ROOT)} imports {module}")
    return found


@pytest.mark.parametrize("target", FORBIDDEN)
def test_boundary_is_respected(target):
    path = ROOT / target
    assert path.exists(), f"{target} no longer exists; update FORBIDDEN"
    assert violations(path, FORBIDDEN[target]) == []
