#!/usr/bin/env python3
"""Phase 0 Verification Script.

Executes standalone verification using Python standard library:
1. Validates directory structure against DocAgent_Final_Architecture.md.
2. Validates pyproject.toml syntax and required metadata using tomllib.
3. Validates configuration files exist with expected structure.
4. Validates SQLite WAL mode and FTS5 virtual table capabilities.
5. Validates .gitignore patterns and data directory exclusion.
6. Validates ADR count and presence.
"""

import re
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def check(description: str, condition: bool, details: str = "") -> bool:
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {description}")
    if not condition and details:
        print(f"       -> Details: {details}")
    return condition


def verify_files_and_directories() -> bool:
    print("\n--- 1. Directory Structure & File Verification ---")
    all_ok = True

    required_files = [
        "pyproject.toml",
        "uv.lock",
        "README.md",
        ".gitignore",
        ".env.example",
        "LICENSE",
        "docs/blueprint/DocAgent_Product_Blueprint.md",
        "docs/architecture/DocAgent_Final_Architecture.md",
        "docs/architecture/DocAgent_Workflow_Diagrams.md",
        "docs/governance/DocAgent_Graphify_Development_Protocol.md",
        "docs/architecture/PHASE_0_ARCHITECTURE_REVIEW.md",
        "docs/technical/DEVELOPMENT_STANDARDS.md",
        "docs/technical/MODULE_RESPONSIBILITIES.md",
        "docs/technical/RESOURCE_OWNERSHIP.md",
        "docs/technical/DIRECTORY_MILESTONE_MAPPING.md",
        "frontend/README.md",
    ]
    for rf in required_files:
        p = PROJECT_ROOT / rf
        all_ok = (
            check(
                f"Required file exists: {rf}",
                p.is_file(),
                f"Path not found: {p}",
            )
            and all_ok
        )

    src_subpackages = [
        "agent_core",
        "agent_governance",
        "knowledge",
        "skills",
        "tools",
        "memory",
        "models",
        "document_intelligence",
        "workflows",
        "learning",
        "persistence",
        "observability",
        "api",
    ]
    for sp in src_subpackages:
        p = PROJECT_ROOT / "src" / "docagent" / sp
        init_file = p / "__init__.py"
        all_ok = (
            check(
                f"Package src/docagent/{sp} with __init__.py",
                p.is_dir() and init_file.is_file(),
                f"Directory or __init__.py missing at {p}",
            )
            and all_ok
        )

    external_dirs = [
        "config/application",
        "config/models",
        "config/tools",
        "config/document_taxonomy",
        "config/policies",
        "config/runtime",
        "knowledge_base/core",
        "knowledge_base/financial",
        "knowledge_base/accounting",
        "knowledge_base/legal",
        "knowledge_base/corporate",
        "knowledge_base/regulatory",
        "knowledge_base/investment",
        "knowledge_base/organisation",
        "skills_registry/document_analysis",
        "skills_registry/financial_analysis",
        "skills_registry/legal_analysis",
        "skills_registry/corporate_analysis",
        "skills_registry/general",
        "data/raw",
        "data/processed",
        "data/database",
        "data/memory",
        "data/artifacts",
        "data/cache",
        "data/temporary",
        "tests/unit",
        "tests/integration",
        "tests/evaluation",
        "tests/security",
        "docs/decisions",
    ]
    for ed in external_dirs:
        p = PROJECT_ROOT / ed
        all_ok = (
            check(
                f"Directory exists: {ed}",
                p.is_dir(),
                f"Path not found: {p}",
            )
            and all_ok
        )

    return all_ok


def verify_adrs() -> bool:
    print("\n--- 2. Architectural Decision Records (ADRs) ---")
    decisions_dir = PROJECT_ROOT / "docs" / "decisions"
    adrs = sorted(decisions_dir.glob("ADR-*.md"))
    all_ok = check(
        "All 15 Phase 0 ADRs present",
        len(adrs) >= 15,
        f"Found {len(adrs)} ADRs, expected at least 15",
    )
    for adr in adrs:
        print(f"       - {adr.name}")
    return all_ok


def verify_pyproject_toml() -> bool:
    print("\n--- 3. pyproject.toml Configuration ---")
    pyproject_path = PROJECT_ROOT / "pyproject.toml"
    with open(pyproject_path, "rb") as f:
        config = tomllib.load(f)

    project = config.get("project", {})
    all_ok = True
    all_ok = check("Project name is 'docagent'", project.get("name") == "docagent") and all_ok
    all_ok = check("Project version is '0.1.0'", project.get("version") == "0.1.0") and all_ok
    all_ok = (
        check(
            "Python requirement >=3.12,<3.14",
            project.get("requires-python") == ">=3.12,<3.14",
        )
        and all_ok
    )

    deps = project.get("dependencies", [])
    has_pydantic = any("pydantic" in d for d in deps)
    has_pyyaml = any("pyyaml" in d for d in deps)
    all_ok = check("Core dependency pydantic specified", has_pydantic) and all_ok
    all_ok = check("Core dependency pyyaml specified", has_pyyaml) and all_ok

    build_system = config.get("build-system", {})
    all_ok = (
        check(
            "Build backend is hatchling",
            build_system.get("build-backend") == "hatchling.build",
        )
        and all_ok
    )

    return all_ok


def verify_config_files() -> bool:
    print("\n--- 4. Configuration & Template Files ---")
    config_files = [
        ("config/policies/constitution.yaml", r"^constitution:"),
        ("config/application/settings.yaml", r"^application:"),
        ("config/models/registry.yaml", r"^(capabilities|defaults):"),
        ("config/tools/registry.yaml", r"^tools:"),
        ("config/document_taxonomy/taxonomy.yaml", r"^(version|domains|modalities):"),
        ("config/runtime/runtime_limits.yaml", r"^loop_limits:"),
        ("skills_registry/skills_template.yaml", r"^skill:"),
        ("knowledge_base/knowledge_template.yaml", r"^knowledge_resource:"),
    ]
    all_ok = True
    for rel_path, expected_root_pattern in config_files:
        p = PROJECT_ROOT / rel_path
        if not p.is_file():
            all_ok = (
                check(
                    f"Config file exists: {rel_path}",
                    False,
                    f"File not found: {p}",
                )
                and all_ok
            )
            continue

        content = p.read_text(encoding="utf-8")
        matches = bool(re.search(expected_root_pattern, content, re.MULTILINE))
        all_ok = (
            check(
                f"Config file valid: {rel_path}",
                matches,
                f"Expected pattern '{expected_root_pattern}' not found in {rel_path}",
            )
            and all_ok
        )

    return all_ok


def verify_sqlite_wal_and_fts5() -> bool:
    print("\n--- 5. SQLite WAL Mode and FTS5 Capability ---")
    all_ok = True
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp_file:
        tmp_path = Path(tmp_file.name)

    try:
        conn = sqlite3.connect(tmp_path)
        cur = conn.cursor()

        cur.execute("PRAGMA journal_mode=WAL;")
        mode = cur.fetchone()[0]
        all_ok = (
            check(
                "SQLite WAL journal mode enabled",
                mode.lower() == "wal",
                f"Got {mode}",
            )
            and all_ok
        )

        cur.execute("CREATE VIRTUAL TABLE test_fts USING fts5(content);")
        cur.execute("INSERT INTO test_fts (content) VALUES ('DocAgent autonomous intelligence');")
        conn.commit()

        cur.execute("SELECT content FROM test_fts WHERE test_fts MATCH 'autonomous';")
        rows = cur.fetchall()
        all_ok = (
            check(
                "SQLite FTS5 full-text indexing query",
                len(rows) == 1,
                f"Rows: {rows}",
            )
            and all_ok
        )
        conn.close()
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
        wal_file = tmp_path.with_name(tmp_path.name + "-wal")
        shm_file = tmp_path.with_name(tmp_path.name + "-shm")
        if wal_file.exists():
            wal_file.unlink()
        if shm_file.exists():
            shm_file.unlink()

    return all_ok


def verify_git_and_gitignore() -> bool:
    print("\n--- 6. Git Status & Exclusion Verification ---")
    all_ok = True
    git_dir = PROJECT_ROOT / ".git"
    all_ok = check("Git repository initialized", git_dir.is_dir()) and all_ok

    test_data_file = PROJECT_ROOT / "data" / "raw" / "_verification_test.bin"
    test_data_file.write_bytes(b"temp verification data")
    try:
        res = subprocess.run(
            ["git", "status", "--ignored", "-s", str(test_data_file)],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
        )
        is_ignored = res.stdout.startswith("!!")
        all_ok = (
            check(
                "data/ directory contents correctly ignored by .gitignore",
                is_ignored,
                f"Git status returned: {res.stdout.strip()}",
            )
            and all_ok
        )
    finally:
        if test_data_file.exists():
            test_data_file.unlink()

    return all_ok


def main() -> int:
    print("==================================================")
    print("DocAgent Phase 0 Foundation Verification")
    print("==================================================")

    results = [
        verify_files_and_directories(),
        verify_adrs(),
        verify_pyproject_toml(),
        verify_config_files(),
        verify_sqlite_wal_and_fts5(),
        verify_git_and_gitignore(),
    ]

    print("\n==================================================")
    if all(results):
        print("ALL PHASE 0 VERIFICATION CHECKS PASSED SUCCESSFULLY.")
        print("==================================================")
        return 0
    else:
        print("SOME CHECKS FAILED. PLEASE REVIEW DETAILS ABOVE.")
        print("==================================================")
        return 1


if __name__ == "__main__":
    sys.exit(main())
