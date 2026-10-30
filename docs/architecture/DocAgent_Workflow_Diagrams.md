# DocAgent — Workflow Diagrams

**Status:** Proposed v1.0 baseline  
**Date:** 30 October 2026

## 1. End-to-end autonomous task workflow

```mermaid
flowchart TD
    A([User submits objective and/or files]) --> B[Create task and record inputs]
    B --> C[Identify file formats, integrity and modality]
    C --> D[Understand documents and classify content]
    D --> E{Classification sufficiently reliable?}
    E -- No --> F[Inspect further / request clarification]
    F --> D
    E -- Yes --> G[Interpret user intent and desired output]
    G --> H[Retrieve applicable governance, context and memory]
    H --> I[Retrieve relevant knowledge and candidate skills]
    I --> J[Agent Core creates bounded execution plan]
    J --> K{Plan permitted by policy?}
    K -- No --> L[Refuse, constrain or request approval]
    L --> Z([Record outcome and explain])
    K -- Yes --> M[Select tools and model capabilities]
    M --> N[Execute step through permission broker]
    N --> O[Persist result, event and checkpoint]
    O --> P[Evaluate result against step criteria]
    P --> Q{Complete and sufficiently verified?}
    Q -- No --> R{Can safely replan within limits?}
    R -- Yes --> J
    R -- No --> S[Record limitation / unresolved issue]
    Q -- Yes --> T[Assemble evidence-backed deliverables]
    S --> T
    T --> U[Verify deliverables and provenance]
    U --> V[Persist artifacts, versions and final task state]
    V --> W([Present results, evidence and caveats])
```

## 2. Document understanding and classification

```mermaid
flowchart TD
    A[Uploaded file] --> B[Validate file, size, hash and safety]
    B --> C[Identify technical format]
    C --> D{Format supported?}
    D -- No --> E[Explain unsupported format / request conversion]
    D -- Yes --> F[Inspect pages, sheets, slides or content units]
    F --> G[Detect digital, scanned or mixed content]
    G --> H[Render / parse / OCR as applicable]
    H --> I[Build preliminary content structure]
    I --> J[Classify domain, type and subtype]
    J --> K[Identify segments and page-level labels]
    K --> L[Extract metadata, dates, periods and entities]
    L --> M[Assign confidence and retain classification evidence]
    M --> N{Known or confidently classified?}
    N -- Yes --> O[Create / update Canonical Document Object]
    N -- No --> P[Mark unknown or uncertain; use general understanding]
    P --> O
    O --> Q[Return structured document profile to Agent Core]
```

A single uploaded file may contain multiple documents or sections. Classification must support multi-label and segment/page-level outcomes, not only one label per file.

## 3. Agent planning, skill and tool routing

```mermaid
flowchart TD
    A[Document profile + user request] --> B[Interpret task intent]
    B --> C[Define expected output and completion criteria]
    C --> D[Retrieve applicable policy and permissions]
    D --> E[Retrieve relevant knowledge]
    E --> F[Discover candidate skills]
    F --> G[Discover required tools and model capabilities]
    G --> H{Existing skill sufficient?}
    H -- Yes --> I[Select and configure skill]
    H -- Partly --> J[Combine skills and general capabilities]
    H -- No --> K[Use safe general-purpose analysis or ask user]
    I --> L[Build execution plan]
    J --> L
    K --> L
    L --> M[Policy evaluation]
    M --> N{Allowed within autonomy level?}
    N -- No --> O[Stop, constrain or seek approval]
    N -- Yes --> P[Execute bounded steps]
    P --> Q[Evaluate and replan if needed]
```

## 4. Evidence and validation

```mermaid
flowchart TD
    A[Extracted or generated result] --> B[Attach source page / block / coordinates]
    B --> C[Source grounding check]
    C --> D[Extraction validation]
    D --> E[Semantic and type validation]
    E --> F[Mathematical validation if numeric]
    F --> G[Cross-document validation if applicable]
    G --> H{Risk or uncertainty requires human review?}
    H -- Yes --> I[Flag for human validation]
    H -- No --> J[Assign result status]
    I --> J
    J --> K[EXTRACTED / CALCULATED / INFERRED / CORRECTED / UNVERIFIED]
    K --> L[Persist provenance, method, model and versions]
    L --> M[Include evidence and caveats in deliverable]
```

A source citation does not prove correctness. Each validation layer records pass, fail, not-applicable or unresolved status.

## 5. Task persistence and recovery

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> INGESTING
    INGESTING --> UNDERSTANDING
    UNDERSTANDING --> PLANNING
    PLANNING --> POLICY_CHECK
    POLICY_CHECK --> WAITING_APPROVAL: approval required
    POLICY_CHECK --> RUNNING: permitted
    WAITING_APPROVAL --> RUNNING: approved
    WAITING_APPROVAL --> CANCELLED: rejected / cancelled
    RUNNING --> CHECKPOINTED
    CHECKPOINTED --> RUNNING: resume
    RUNNING --> EVALUATING
    EVALUATING --> PLANNING: bounded replan
    EVALUATING --> VERIFYING: step criteria met
    VERIFYING --> COMPLETED: deliverables verified
    VERIFYING --> NEEDS_REVIEW: unresolved material issue
    RUNNING --> FAILED: unrecoverable error
    RUNNING --> CANCELLED: user cancellation
    FAILED --> RUNNING: safe retry / resume
    COMPLETED --> [*]
    NEEDS_REVIEW --> [*]
    CANCELLED --> [*]
```

Persist current state, append-only events, step/tool results, checkpoints and artifacts. Retry only where tool semantics make it safe; use idempotency keys for applicable writes.

## 6. MVP: Annual Report + Audit Report

```mermaid
flowchart TD
    A[Upload Annual Report + Audit Report] --> B[Identify files and reporting periods]
    B --> C[Classify document sections and audit report]
    C --> D[Create CDOs and evidence index]
    D --> E[Select annual-report-audit-analysis skill]
    E --> F[Extract financial statements and notes]
    E --> G[Extract audit opinion, KAMs, qualifications and observations]
    F --> H[Normalise periods, units and line items]
    G --> I[Structure audit findings]
    H --> J[Calculate ratios and trends deterministically]
    I --> K[Map audit observations to relevant disclosures where possible]
    J --> L[Cross-check totals, periods and consistency]
    K --> L
    L --> M[Validate source evidence and calculations]
    M --> N[Flag missing, inconsistent or uncertain information]
    N --> O[Generate report with page references and calculation trace]
    O --> P[Persist task, results, versions and artifacts]
    P --> Q[Present report and unresolved issues]
```

## 7. Human approval boundaries

```mermaid
flowchart TD
    A[Agent proposes action] --> B[Classify action and required autonomy level]
    B --> C{Level 1: read/analyse/report?}
    C -- Yes --> D[Run autonomously within limits]
    C -- No --> E{Level 2: approved workspace operation?}
    E -- Yes --> F[Check scoped permission and execute]
    E -- No --> G{Level 3: external or consequential?}
    G -- Yes --> H[Require explicit approval and policy authorisation]
    G -- No --> I[Reject or request clarification]
    H --> J{Approved?}
    J -- Yes --> K[Execute with audit trail]
    J -- No --> L[Do not execute]
```

Initial POC: Level 1 enabled; narrowly scoped Level 2 only after controls exist; Level 3 disabled.
