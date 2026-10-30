# DocAgent Resource Ownership & Single Source of Truth

To prevent duplication and configuration drift, each asset type in DocAgent has exactly one authoritative owner.

## Ownership Matrix

| Asset Type | Authoritative Location | Consuming / Loading Module | Description |
|---|---|---|---|
| **Agent Constitution** | `config/policies/constitution.yaml` | `agent_governance` | Core principles, autonomy levels (L1/L2/L3), guardrails, and precedence. |
| **Operational Policies** | `config/policies/` | `agent_governance` | Security, permission, and execution policy rules. |
| **Application Settings** | `config/application/settings.yaml` | `api`, `persistence` | Port, host, paths, file limits, and runtime flags. |
| **Model Registry** | `config/models/registry.yaml` | `models` | Capabilities, providers (Ollama, MLX), and routing rules. |
| **Tool Registry** | `config/tools/registry.yaml` | `tools` | Tool metadata, parameter schemas, and permission tiers. |
| **Document Taxonomy** | `config/document_taxonomy/taxonomy.yaml`| `document_intelligence` | Hierarchical, multi-label domain, type, and subtype definitions. |
| **Runtime Limits** | `config/runtime/runtime_limits.yaml` | `agent_core` | Max iterations, timeouts, and resource thresholds. |
| **Domain Knowledge** | `knowledge_base/` | `knowledge` | External accounting, legal, financial, and regulatory guidelines. |
| **Declarative Skills** | `skills_registry/` | `skills` | Declarative multi-step procedural skill definitions. |
| **Runtime Data & State**| `data/` | `persistence` | Git-ignored raw uploads, SQLite databases, memory stores, and artifacts. |
| **Documentation** | `docs/` | Humans & Antigravity | Blueprints, architecture, ADRs, standards, and milestone reports. |

## Golden Rules

1. **Code vs. Content Separation**: Code in `src/docagent/` contains mechanisms (parsers, loaders, executors), never domain knowledge or hardcoded business rules.
2. **No Duplicate Governance**: `config/policies/constitution.yaml` is the sole runtime source of truth for the Agent Constitution. Explanatory prose in `docs/` is descriptive, not the executable configuration.
3. **Data Isolation**: The `data/` directory is strictly excluded from version control and must never contain committed test fixtures or configuration.
