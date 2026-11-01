"""Lightweight Pydantic Schema and Consistency Validation for Configuration Files.

Validates that all YAML configuration files conform to expected schemas,
maintain internal cross-references, and do not leak secrets.
"""

import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


# --- Pydantic Schemas for Configuration Validation ---


class IdentityModel(BaseModel):
    name: str
    version: str
    role: str
    mandate: str


class PrincipleModel(BaseModel):
    description: str
    enforcement: str


class AutonomyLevelModel(BaseModel):
    name: str
    description: str
    approval_required: bool
    status: str | None = None
    permitted_actions: list[str] | None = None
    restrictions: list[str] | None = None


class ConstitutionModel(BaseModel):
    identity: IdentityModel
    core_principles: dict[str, PrincipleModel]
    autonomy_levels: dict[str, AutonomyLevelModel]
    precedence_hierarchy: dict[int, str]


class ConstitutionRoot(BaseModel):
    constitution: ConstitutionModel


class ApplicationSettingsModel(BaseModel):
    name: str
    version: str
    environment: str
    debug: bool


class ServerSettingsModel(BaseModel):
    host: str
    port: int
    cors_allowed_origins: list[str]


class StorageSettingsModel(BaseModel):
    data_root: str
    database_path: str
    raw_documents_dir: str
    processed_dir: str
    artifacts_dir: str
    cache_dir: str
    temporary_dir: str


class LimitsSettingsModel(BaseModel):
    max_document_size_bytes: int
    max_document_pages: int
    allowed_file_extensions: list[str]


class SettingsRoot(BaseModel):
    application: ApplicationSettingsModel
    server: ServerSettingsModel
    storage: StorageSettingsModel
    limits: LimitsSettingsModel


class PreferredModel(BaseModel):
    provider: str
    model: str


class CapabilityModel(BaseModel):
    description: str
    min_context_window: int
    required_features: list[str]
    preferred_models: list[PreferredModel]


class ModelDefaultsModel(BaseModel):
    provider: str
    context_window_tokens: int
    temperature: float
    timeout_seconds: int


class ProviderConfigModel(BaseModel):
    type: str
    base_url: str | None = None
    health_endpoint: str | None = None
    runtime_package: str | None = None
    device: str | None = None


class ModelRegistryRoot(BaseModel):
    defaults: ModelDefaultsModel
    capabilities: dict[str, CapabilityModel]
    providers: dict[str, ProviderConfigModel]


class ToolModel(BaseModel):
    name: str
    category: str
    autonomy_level: str
    description: str
    timeout_seconds: int = 30
    read_only: bool = True
    status: str | None = None
    path_constraint: str | None = None


class ToolRegistryRoot(BaseModel):
    tools: dict[str, ToolModel]


class TaxonomyDomainType(BaseModel):
    subtypes: list[str]
    typical_segments: list[str] | None = None


class TaxonomyDomain(BaseModel):
    name: str
    types: dict[str, TaxonomyDomainType]


class TaxonomyModality(BaseModel):
    id: str
    description: str


class TaxonomyRoot(BaseModel):
    version: str
    modalities: list[TaxonomyModality]
    domains: dict[str, TaxonomyDomain]


class LoopLimitsModel(BaseModel):
    max_iterations_per_task: int
    max_replans_per_step: int
    task_timeout_seconds: int
    step_timeout_seconds: int


class ToolLimitsModel(BaseModel):
    max_tool_invocations_per_task: int
    max_parallel_tool_calls: int
    consecutive_tool_failures_before_pause: int


class ResourceLimitsModel(BaseModel):
    max_resident_memory_mb: int
    max_sqlite_busy_timeout_ms: int
    max_document_file_size_mb: int
    max_pages_per_analysis_batch: int


class RetryPolicyModel(BaseModel):
    max_retries: int
    exponential_backoff_base_seconds: float


class RuntimeLimitsRoot(BaseModel):
    loop_limits: LoopLimitsModel
    tool_limits: ToolLimitsModel
    resource_limits: ResourceLimitsModel
    retry_policy: RetryPolicyModel


class SkillStep(BaseModel):
    step: int
    name: str
    instruction: str
    tool: str | None = None
    expected_output: str | None = None


class SkillModel(BaseModel):
    id: str
    name: str
    version: str
    status: str
    metadata: dict[str, Any]
    purpose: str
    required_knowledge: list[str]
    required_tools: list[str]
    procedure_steps: list[SkillStep]
    verification_criteria: list[str]


class SkillTemplateRoot(BaseModel):
    skill: SkillModel


class KnowledgeGovernance(BaseModel):
    authority: str
    jurisdiction: str
    effective_date: str
    superseded_by: str | None = None
    reviewed_at: str


class KnowledgeModel(BaseModel):
    id: str
    title: str
    version: str
    status: str
    governance: KnowledgeGovernance
    domain: str
    applicable_document_types: list[str]
    summary: str
    key_rules: list[dict[str, Any]]
    conflicts_and_precedence: dict[str, Any]


class KnowledgeTemplateRoot(BaseModel):
    knowledge_resource: KnowledgeModel


# --- Tests ---


def load_yaml(path: Path) -> dict[str, Any]:
    assert path.is_file(), f"File does not exist: {path}"
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    assert isinstance(data, dict), f"YAML did not parse as dict: {path}"
    return data


def test_constitution_schema() -> None:
    data = load_yaml(PROJECT_ROOT / "config" / "policies" / "constitution.yaml")
    parsed = ConstitutionRoot.model_validate(data)
    assert parsed.constitution.identity.name == "DocAgent"
    assert "level_1" in parsed.constitution.autonomy_levels
    assert "level_2" in parsed.constitution.autonomy_levels
    assert "level_3" in parsed.constitution.autonomy_levels
    assert parsed.constitution.autonomy_levels["level_1"].approval_required is False
    assert parsed.constitution.autonomy_levels["level_3"].approval_required is True


def test_organization_policies_schema() -> None:
    from docagent.agent_governance.organization import OrganizationPoliciesConfig

    data = load_yaml(PROJECT_ROOT / "config" / "policies" / "organization_policies.yaml")
    parsed = OrganizationPoliciesConfig.model_validate(data)
    assert len(parsed.policies) >= 2
    assert any(p.policy_id == "ORG-COMPLIANCE-001" for p in parsed.policies)


def test_settings_schema() -> None:
    data = load_yaml(PROJECT_ROOT / "config" / "application" / "settings.yaml")
    parsed = SettingsRoot.model_validate(data)
    assert parsed.application.name == "DocAgent"
    assert parsed.server.port == 8000
    assert parsed.limits.max_document_size_bytes > 0


def test_model_registry_schema() -> None:
    data = load_yaml(PROJECT_ROOT / "config" / "models" / "registry.yaml")
    parsed = ModelRegistryRoot.model_validate(data)
    assert "reasoning_general" in parsed.capabilities
    assert parsed.defaults.provider in parsed.providers
    for cap_name, cap in parsed.capabilities.items():
        assert len(cap.preferred_models) > 0, f"Capability {cap_name} has no preferred models"
        for pm in cap.preferred_models:
            assert pm.provider in parsed.providers, (
                f"Model provider '{pm.provider}' not defined in providers section"
            )


def test_tool_registry_schema() -> None:
    data = load_yaml(PROJECT_ROOT / "config" / "tools" / "registry.yaml")
    parsed = ToolRegistryRoot.model_validate(data)
    valid_levels = {"level_1", "level_2", "level_3"}
    for tool_name, tool in parsed.tools.items():
        assert tool.autonomy_level in valid_levels, (
            f"Tool {tool_name} has invalid autonomy level {tool.autonomy_level}"
        )
        if tool.autonomy_level == "level_3":
            assert tool.status == "PROHIBITED_IN_INITIAL_POC"


def test_document_taxonomy_schema() -> None:
    data = load_yaml(PROJECT_ROOT / "config" / "document_taxonomy" / "taxonomy.yaml")
    parsed = TaxonomyRoot.model_validate(data)
    assert len(parsed.modalities) >= 3
    assert "financial" in parsed.domains
    assert "financial_and_accounting" in parsed.domains


def test_runtime_limits_schema() -> None:
    data = load_yaml(PROJECT_ROOT / "config" / "runtime" / "runtime_limits.yaml")
    parsed = RuntimeLimitsRoot.model_validate(data)
    assert parsed.loop_limits.max_iterations_per_task == 25
    assert parsed.loop_limits.task_timeout_seconds == 300
    assert parsed.tool_limits.max_tool_invocations_per_task == 50
    assert parsed.resource_limits.max_resident_memory_mb == 4096


def test_skills_template_schema() -> None:
    data = load_yaml(PROJECT_ROOT / "skills_registry" / "skills_template.yaml")
    parsed = SkillTemplateRoot.model_validate(data)
    assert parsed.skill.status in {"draft", "active", "deprecated"}


def test_knowledge_template_schema() -> None:
    data = load_yaml(PROJECT_ROOT / "knowledge_base" / "knowledge_template.yaml")
    parsed = KnowledgeTemplateRoot.model_validate(data)
    assert parsed.knowledge_resource.status in {"active", "superseded", "draft"}


def test_cross_config_consistency() -> None:
    """Verify cross-file consistency between tools, skills, taxonomy, and constitution."""
    tools_data = load_yaml(PROJECT_ROOT / "config" / "tools" / "registry.yaml")
    skill_data = load_yaml(PROJECT_ROOT / "skills_registry" / "skills_template.yaml")
    tax_data = load_yaml(PROJECT_ROOT / "config" / "document_taxonomy" / "taxonomy.yaml")

    # 1. Tools required by skill exist in tool registry
    registered_tools = set(tools_data["tools"].keys())
    for req_tool in skill_data["skill"]["required_tools"]:
        assert req_tool in registered_tools, f"Skill requires unregistered tool: '{req_tool}'"

    # 2. Skill steps using a tool reference a registered tool
    for step in skill_data["skill"]["procedure_steps"]:
        tool_ref = step.get("tool")
        if tool_ref:
            assert tool_ref in registered_tools, (
                f"Step {step['step']} references unregistered tool: '{tool_ref}'"
            )

    # 3. Target document types in skill exist in taxonomy
    all_taxonomy_types: set[str] = set()
    for domain in tax_data["domains"].values():
        all_taxonomy_types.update(domain["types"].keys())

    for target_doc in skill_data["skill"]["metadata"]["target_document_types"]:
        assert target_doc in all_taxonomy_types, (
            f"Skill target doc type '{target_doc}' not defined in taxonomy"
        )


def test_no_secrets_in_config_files() -> None:
    """Ensure no real or fake API keys, tokens, or private keys exist in config files."""
    secret_patterns = [
        re.compile(
            r"(?i)(api[_-]?key|secret|password|bearer|token)\s*[:=]\s*['\"][A-Za-z0-9_-]{16,}['\"]"
        ),
        re.compile(r"-----BEGIN (RSA|EC|OPENSSH|PRIVATE) KEY-----"),
    ]
    config_dir = PROJECT_ROOT / "config"
    for config_file in config_dir.rglob("*.yaml"):
        content = config_file.read_text(encoding="utf-8")
        for pattern in secret_patterns:
            match = pattern.search(content)
            secret_preview = match.group(0) if match else ""
            assert match is None, (
                f"Potential secret in {config_file.relative_to(PROJECT_ROOT)}: {secret_preview}"
            )
