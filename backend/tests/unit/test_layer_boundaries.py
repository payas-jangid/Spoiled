"""Architectural tests enforcing clean Ports & Adapters dependency rules."""

import ast
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[2] / "app"

DOMAIN_FORBIDDEN_PREFIXES = (
    "fastapi",
    "starlette",
    "sqlalchemy",
    "redis",
    "httpx",
    "pydantic",
    "pydantic_settings",
    "app.adapters",
    "app.services",
    "app.api",
    "app.workers",
    "app.container",
    "app.main",
)

SERVICES_FORBIDDEN_PREFIXES = (
    "fastapi",
    "starlette",
    "sqlalchemy",
    "redis",
    "app.adapters",
    "app.api",
    "app.workers",
    "app.container",
    "app.main",
)


def _extract_imports(file_path: Path) -> list[str]:
    tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
    return imports


def _matches_forbidden(module_name: str, forbidden: tuple[str, ...]) -> bool:
    return any(
        module_name == prefix or module_name.startswith(f"{prefix}.")
        for prefix in forbidden
    )


def test_domain_layer_has_no_framework_or_outer_layer_imports() -> None:
    """Domain code must stay isolated from frameworks, DB, Redis, and outer layers."""
    domain_dir = APP_ROOT / "domain"
    violations: list[str] = []

    for py_file in sorted(domain_dir.rglob("*.py")):
        for imported in _extract_imports(py_file):
            if _matches_forbidden(imported, DOMAIN_FORBIDDEN_PREFIXES):
                violations.append(f"{py_file.name} imports forbidden module '{imported}'")

    assert violations == []


def test_services_layer_depends_only_on_domain_ports() -> None:
    """Services must not import concrete adapters, HTTP routes, or DB/Redis SDKs."""
    services_dir = APP_ROOT / "services"
    violations: list[str] = []

    for py_file in sorted(services_dir.rglob("*.py")):
        for imported in _extract_imports(py_file):
            if _matches_forbidden(imported, SERVICES_FORBIDDEN_PREFIXES):
                violations.append(f"{py_file.name} imports forbidden module '{imported}'")

    assert violations == []
