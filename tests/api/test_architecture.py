"""Guards the layer boundaries of clinic_api by inspecting imports.

    api  ->  services  ->  repositories  ->  models
                \\______________\\_____________> domain (errors)

Inner layers must not depend on outer ones, and nothing below `api` may know about HTTP.
"""

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[2] / "api" / "clinic_api"

FORBIDDEN: dict[str, tuple[str, ...]] = {
    "domain": (
        "fastapi",
        "starlette",
        "pydantic",
        "sqlalchemy",
        "clinic_api.models",
        "clinic_api.repositories",
        "clinic_api.services",
        "clinic_api.api",
    ),
    "models": (
        "fastapi",
        "starlette",
        "clinic_api.repositories",
        "clinic_api.services",
        "clinic_api.api",
    ),
    "repositories": ("fastapi", "starlette", "clinic_api.services", "clinic_api.api"),
    "services": ("fastapi", "starlette", "clinic_api.api"),
    "api/routers": ("sqlalchemy", "clinic_api.repositories", "clinic_api.db"),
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


def violations(layer: str, forbidden: tuple[str, ...]) -> list[str]:
    found = []
    for path in sorted((PACKAGE / layer).rglob("*.py")):
        for module in imported_modules(path):
            if any(module == f or module.startswith(f + ".") for f in forbidden):
                found.append(f"{path.relative_to(PACKAGE)} imports {module}")
    return found


@pytest.mark.parametrize("layer", FORBIDDEN)
def test_layer_does_not_import_outer_layers(layer):
    assert (PACKAGE / layer).is_dir()
    assert violations(layer, FORBIDDEN[layer]) == []
