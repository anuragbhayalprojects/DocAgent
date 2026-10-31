"""Architecture boundary and dependency integrity tests."""

import ast
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_DIR = PROJECT_ROOT / "src" / "docagent"


def test_runtime_does_not_import_sqlite_repository() -> None:
    """Enforce architectural boundary: agent_core must not import concrete SQLite repository.

    The Agent Core and Runtime must depend solely on the abstract TaskRepository interface,
    preserving Dependency Inversion (ADR-0002).
    """
    agent_core_dir = SRC_DIR / "agent_core"
    violations: list[str] = []

    for py_file in agent_core_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "sqlite_repository" in alias.name:
                        violations.append(f"{py_file.name}:{node.lineno} imports '{alias.name}'")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and "sqlite_repository" in node.module
            ):
                violations.append(f"{py_file.name}:{node.lineno} imports from '{node.module}'")

    assert not violations, (
        "Architectural boundary violation: agent_core directly imports SQLite repository:\n"
        + "\n".join(violations)
    )


def test_no_circular_imports_in_docagent() -> None:
    """Enforce that no circular imports exist within the docagent codebase."""
    # Build a directed adjacency graph of internal docagent imports
    import_graph: dict[str, set[str]] = {}

    for py_file in SRC_DIR.rglob("*.py"):
        rel_path = py_file.relative_to(SRC_DIR.parent)
        # Module name e.g. docagent.agent_core.runtime.runtime
        parts = list(rel_path.with_suffix("").parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        mod_name = ".".join(parts)

        if mod_name not in import_graph:
            import_graph[mod_name] = set()

        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            imported_mod: str | None = None
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("docagent"):
                        imported_mod = alias.name
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    # Relative import
                    base_parts = parts[:-1] if py_file.name != "__init__.py" else parts
                    # Go up node.level - 1 levels
                    prefix_parts = base_parts[: len(base_parts) - (node.level - 1)]
                    sub = node.module.split(".") if node.module else []
                    imported_mod = ".".join(prefix_parts + sub)
                elif node.module and node.module.startswith("docagent"):
                    imported_mod = node.module

            if imported_mod and imported_mod.startswith("docagent"):
                import_graph[mod_name].add(imported_mod)

    # Detect cycles using DFS
    visited: dict[str, int] = {}  # 0: visiting, 1: visited
    cycles: list[list[str]] = []

    def dfs(node: str, path: list[str]) -> None:
        visited[node] = 0
        path.append(node)

        for neighbor in import_graph.get(node, []):
            # Target is the most specific matching module in import_graph
            target: str | None = None
            if neighbor in import_graph:
                target = neighbor
            else:
                # Check if a prefix matches an existing module
                candidates = [m for m in import_graph if neighbor.startswith(m + ".")]
                if candidates:
                    target = max(candidates, key=len)

            if target and target != node:
                if visited.get(target) == 0:
                    # Found a cycle!
                    cycle_start = path.index(target)
                    cycles.append(path[cycle_start:] + [target])
                elif target not in visited:
                    dfs(target, path)

        path.pop()
        visited[node] = 1

    for mod in list(import_graph.keys()):
        if mod not in visited:
            dfs(mod, [])

    assert not cycles, f"Circular dependencies detected in docagent: {cycles}"


def test_tools_module_does_not_import_agent_core() -> None:
    """Enforce architectural decoupling: tools module must not import from agent_core."""
    tools_dir = SRC_DIR / "tools"
    violations: list[str] = []

    for py_file in tools_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "docagent.agent_core" in alias.name:
                        violations.append(f"{py_file.name}:{node.lineno} imports '{alias.name}'")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and "docagent.agent_core" in node.module
            ):
                violations.append(f"{py_file.name}:{node.lineno} imports from '{node.module}'")

    assert not violations, (
        "Architectural boundary violation: tools directly imports agent_core:\n"
        + "\n".join(violations)
    )


def test_governance_module_does_not_import_agent_core() -> None:
    """Enforce architectural decoupling: governance module must not import from agent_core."""
    gov_dir = SRC_DIR / "agent_governance"
    violations: list[str] = []

    for py_file in gov_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "docagent.agent_core" in alias.name:
                        violations.append(f"{py_file.name}:{node.lineno} imports '{alias.name}'")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and "docagent.agent_core" in node.module
            ):
                violations.append(f"{py_file.name}:{node.lineno} imports from '{node.module}'")

    assert not violations, (
        "Architectural boundary violation: agent_governance directly imports agent_core:\n"
        + "\n".join(violations)
    )


def test_models_module_does_not_import_agent_core() -> None:
    """Enforce architectural decoupling: models module must not import from agent_core."""
    models_dir = SRC_DIR / "models"
    violations: list[str] = []

    for py_file in models_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "docagent.agent_core" in alias.name:
                        violations.append(f"{py_file.name}:{node.lineno} imports '{alias.name}'")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and "docagent.agent_core" in node.module
            ):
                violations.append(f"{py_file.name}:{node.lineno} imports from '{node.module}'")

    assert not violations, (
        "Architectural boundary violation: models directly imports agent_core:\n"
        + "\n".join(violations)
    )


def test_models_module_does_not_import_persistence() -> None:
    """Enforce architectural decoupling: models module must not import from persistence."""
    models_dir = SRC_DIR / "models"
    violations: list[str] = []

    for py_file in models_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "docagent.persistence" in alias.name:
                        violations.append(f"{py_file.name}:{node.lineno} imports '{alias.name}'")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and "docagent.persistence" in node.module
            ):
                violations.append(f"{py_file.name}:{node.lineno} imports from '{node.module}'")

    assert not violations, (
        "Architectural boundary violation: models directly imports persistence:\n"
        + "\n".join(violations)
    )


def test_agent_core_does_not_import_concrete_providers() -> None:
    """Enforce architectural decoupling: agent_core must not import concrete provider adapters."""
    agent_core_dir = SRC_DIR / "agent_core"
    violations: list[str] = []

    for py_file in agent_core_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if any(
                        p in alias.name
                        for p in [
                            "docagent.models.providers.ollama",
                            "docagent.models.providers.mlx",
                        ]
                    ):
                        violations.append(f"{py_file.name}:{node.lineno} imports '{alias.name}'")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and any(
                    p in node.module
                    for p in [
                        "docagent.models.providers.ollama",
                        "docagent.models.providers.mlx",
                    ]
                )
            ):
                violations.append(f"{py_file.name}:{node.lineno} imports from '{node.module}'")

    assert not violations, (
        "Architectural boundary violation: agent_core directly imports concrete providers:\n"
        + "\n".join(violations)
    )


def test_agent_core_does_not_import_document_intelligence() -> None:
    """Enforce decoupling: agent_core must not import document_intelligence directly."""
    agent_core_dir = SRC_DIR / "agent_core"
    violations: list[str] = []

    for py_file in agent_core_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "docagent.document_intelligence" in alias.name:
                        violations.append(f"{py_file.name}:{node.lineno} imports '{alias.name}'")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and "docagent.document_intelligence" in node.module
            ):
                violations.append(f"{py_file.name}:{node.lineno} imports from '{node.module}'")

    assert not violations, (
        "Architectural boundary violation: agent_core directly imports document_intelligence:\n"
        + "\n".join(violations)
    )


def test_document_intelligence_does_not_import_agent_core() -> None:
    """Enforce decoupling: document_intelligence must not depend on agent_core."""
    doc_dir = SRC_DIR / "document_intelligence"
    violations: list[str] = []

    for py_file in doc_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "docagent.agent_core" in alias.name:
                        violations.append(f"{py_file.name}:{node.lineno} imports '{alias.name}'")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and "docagent.agent_core" in node.module
            ):
                violations.append(f"{py_file.name}:{node.lineno} imports from '{node.module}'")

    assert not violations, (
        "Architectural boundary violation: document_intelligence directly imports agent_core:\n"
        + "\n".join(violations)
    )
