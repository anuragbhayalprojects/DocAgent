# ADR-0014: Single Source of Truth for External Resources

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Configuration, domain knowledge, skills, and policies can easily become duplicated between Python source files and external assets, leading to configuration drift and conflicting behavior.
- **Decision**: Establish strict single-ownership rules:
  - `src/docagent/knowledge/` contains loading/indexing mechanisms only; all actual domain knowledge lives in `knowledge_base/`.
  - `src/docagent/skills/` contains discovery and execution engines only; all actual skill procedures live in `skills_registry/`.
  - `config/policies/constitution.yaml` is the single authoritative source of truth for runtime governance and autonomy rules.
  - `config/` holds all operational parameters, taxonomies, and tool metadata.
  - `data/` holds all runtime state and is strictly git-ignored.
- **Consequences**:
  - Positive: Zero ambiguity regarding where to edit domain rules or policies; clear separation of engine code from business assets.
  - Negative: Requires robust schema validation loaders in the engine.
