"""Phase 0 Foundation and Architecture Verification Unit Tests.

Standard library unittest test suite validating project structure,
configuration schemas, SQLite capabilities, and packaging standards.
"""

import sqlite3
import tempfile
import tomllib
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


class TestPhase0Foundation(unittest.TestCase):
    """Automated unit test suite for Phase 0 foundation."""

    def test_project_root_files_exist(self) -> None:
        """Verify that essential top-level configuration and metadata files exist."""
        self.assertTrue((PROJECT_ROOT / "pyproject.toml").is_file())
        self.assertTrue((PROJECT_ROOT / "uv.lock").is_file())
        self.assertTrue((PROJECT_ROOT / "README.md").is_file())
        self.assertTrue((PROJECT_ROOT / ".gitignore").is_file())
        self.assertTrue((PROJECT_ROOT / ".env.example").is_file())
        self.assertTrue((PROJECT_ROOT / "LICENSE").is_file())

    def test_core_package_directories_exist(self) -> None:
        """Verify that all approved src/docagent package modules exist with __init__.py."""
        expected_modules = [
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
        src_root = PROJECT_ROOT / "src" / "docagent"
        self.assertTrue(src_root.is_dir())
        self.assertTrue((src_root / "__init__.py").is_file())

        for module in expected_modules:
            mod_dir = src_root / module
            self.assertTrue(mod_dir.is_dir(), f"Missing module directory: {module}")
            self.assertTrue(
                (mod_dir / "__init__.py").is_file(),
                f"Missing __init__.py in module: {module}",
            )

    def test_external_resource_directories_exist(self) -> None:
        """Verify that approved external resource directories exist outside src/."""
        expected_dirs = [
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
        for d in expected_dirs:
            self.assertTrue((PROJECT_ROOT / d).is_dir(), f"Expected directory does not exist: {d}")

    def test_all_15_adrs_exist(self) -> None:
        """Verify that all 15 ADRs specified in the architecture document exist."""
        decisions_dir = PROJECT_ROOT / "docs" / "decisions"
        adrs = list(decisions_dir.glob("ADR-*.md"))
        self.assertGreaterEqual(len(adrs), 15, f"Expected at least 15 ADRs, found {len(adrs)}")

    def test_configuration_yaml_files_structure(self) -> None:
        """Ensure all configuration files exist and have non-empty valid root keys."""
        yaml_configs = [
            (
                PROJECT_ROOT / "config" / "policies" / "constitution.yaml",
                r"(?m)^constitution:",
            ),
            (
                PROJECT_ROOT / "config" / "application" / "settings.yaml",
                r"(?m)^application:",
            ),
            (
                PROJECT_ROOT / "config" / "models" / "registry.yaml",
                r"(?m)^(capabilities|defaults):",
            ),
            (
                PROJECT_ROOT / "config" / "tools" / "registry.yaml",
                r"(?m)^tools:",
            ),
            (
                PROJECT_ROOT / "config" / "document_taxonomy" / "taxonomy.yaml",
                r"(?m)^(version|domains|modalities):",
            ),
            (
                PROJECT_ROOT / "config" / "runtime" / "runtime_limits.yaml",
                r"(?m)^loop_limits:",
            ),
            (
                PROJECT_ROOT / "skills_registry" / "skills_template.yaml",
                r"(?m)^skill:",
            ),
            (
                PROJECT_ROOT / "knowledge_base" / "knowledge_template.yaml",
                r"(?m)^knowledge_resource:",
            ),
        ]

        for file_path, pattern in yaml_configs:
            self.assertTrue(file_path.is_file(), f"Missing file: {file_path}")
            content = file_path.read_text(encoding="utf-8")
            self.assertRegex(
                content,
                pattern,
                f"File {file_path} missing root pattern {pattern}",
            )

    def test_sqlite_wal_and_fts5_capability(self) -> None:
        """Verify that SQLite engine supports WAL mode and FTS5 full-text indexing."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp_file:
            tmp_path = Path(tmp_file.name)

        try:
            conn = sqlite3.connect(tmp_path)
            cursor = conn.cursor()

            cursor.execute("PRAGMA journal_mode=WAL;")
            journal_mode = cursor.fetchone()[0]
            self.assertEqual(journal_mode.lower(), "wal")

            cursor.execute("CREATE VIRTUAL TABLE test_fts USING fts5(doc_id, content);")
            cursor.execute(
                "INSERT INTO test_fts (doc_id, content) "
                "VALUES ('doc1', 'DocAgent financial analysis');"
            )
            conn.commit()

            cursor.execute("SELECT doc_id FROM test_fts WHERE test_fts MATCH 'financial';")
            result = cursor.fetchall()
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0][0], "doc1")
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

    def test_pyproject_toml_valid(self) -> None:
        """Verify pyproject.toml is valid TOML and conforms to required project metadata."""
        pyproject_file = PROJECT_ROOT / "pyproject.toml"
        with open(pyproject_file, "rb") as f:
            data = tomllib.load(f)

        project = data.get("project", {})
        self.assertEqual(project.get("name"), "docagent")
        self.assertEqual(project.get("version"), "0.1.0")
        self.assertEqual(project.get("requires-python"), ">=3.12,<3.14")
        self.assertTrue(any("pydantic" in d for d in project.get("dependencies", [])))
        self.assertTrue(any("pyyaml" in d for d in project.get("dependencies", [])))


if __name__ == "__main__":
    unittest.main()
