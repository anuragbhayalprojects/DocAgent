"""Organization Policy Models and Loader for DocAgent Governance."""

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from docagent.agent_governance.constitution import GovernanceConfigurationError
from docagent.agent_governance.models import PrecedenceLevel


class OrganizationPolicy(BaseModel):
    """Organization-level compliance, regulatory, or operational policy."""

    policy_id: str
    name: str
    description: str = ""
    precedence: PrecedenceLevel = PrecedenceLevel.ORGANIZATION_MANDATORY
    action_restrictions: list[str] = Field(default_factory=list)
    tool_restrictions: list[str] = Field(default_factory=list)
    prohibited_tools: list[str] = Field(default_factory=list)
    requires_approval: bool = False
    is_mandatory: bool = True
    is_active: bool = True


class OrganizationPoliciesConfig(BaseModel):
    """Collection of organization policies."""

    policies: list[OrganizationPolicy] = Field(default_factory=list)


def get_default_org_policies_path() -> Path:
    """Resolve default path to organization_policies.yaml relative to project root."""
    return (
        Path(__file__).resolve().parent.parent.parent.parent
        / "config"
        / "policies"
        / "organization_policies.yaml"
    )


def load_organization_policies(path: Path | str | None = None) -> OrganizationPoliciesConfig:
    """Load and validate organization policies.

    If default path does not exist, returns an empty configuration.
    If an explicit path is provided and missing or invalid, raises GovernanceConfigurationError.
    """
    if path:
        target_path = Path(path)
        if not target_path.exists():
            raise GovernanceConfigurationError(f"Organization policy file not found: {target_path}")
    else:
        target_path = get_default_org_policies_path()
        if not target_path.exists():
            return OrganizationPoliciesConfig()

    try:
        raw_text = target_path.read_text(encoding="utf-8")
        data: Any = yaml.safe_load(raw_text)
    except Exception as e:
        raise GovernanceConfigurationError(
            f"Failed to parse organization policies YAML at {target_path}: {e}"
        ) from e

    if not isinstance(data, dict):
        raise GovernanceConfigurationError(
            f"Invalid organization policies format at {target_path}: expected dictionary root"
        )

    try:
        return OrganizationPoliciesConfig.model_validate(data)
    except Exception as e:
        raise GovernanceConfigurationError(
            f"Organization policy validation failed against schema: {e}"
        ) from e
