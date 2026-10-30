## Mandatory Graphify Usage — DocAgent Development Protocol

Graphify is a mandatory development-context and codebase-understanding tool for this project.

For EVERY development task, milestone, bug fix, refactoring exercise, feature implementation or architectural change:

**Before starting:**
- Inspect and read the latest Graphify-generated output.
- Understand relevant modules, dependencies, entry points, interfaces and data flows.
- Verify that the Graphify output is current against the Git revision and working tree.
- Regenerate it if missing or stale.
- Verify important findings against actual source files and tests.

**During implementation:**
- Use Graphify to understand the architectural impact of proposed changes.
- Identify affected modules and potential dependency or boundary violations.
- Avoid unnecessary exploration, but never rely solely on graph summaries for code-level decisions.

**After implementation:**
- Regenerate or update Graphify following structural changes.
- Review the updated graph for unexpected dependencies, circular relationships and unintended coupling.
- Ensure the graph reflects the latest implementation.

**Reporting:**
- Mention whether Graphify was inspected and updated.
- Specify the output location and graph freshness.
- Report any architectural issues identified.
- If Graphify could not be executed, explicitly state the reason and mark graph validation as pending.

**Authority:**
The approved DocAgent Blueprint, Architecture, Constitution and ADRs remain authoritative. Graphify represents the actual implementation and must not silently redefine the approved architecture.

This instruction is permanent and applies to all future Antigravity tasks and milestone prompts.