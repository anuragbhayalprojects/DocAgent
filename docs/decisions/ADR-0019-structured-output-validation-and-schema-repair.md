# ADR-0019: Structured Output Validation and Bounded Schema Repair

- **Status**: Approved
- **Date**: 2026-10-31
- **Context**: LLM generation outputs are non-deterministic and may output extraneous markdown formatting, broken JSON syntax, or omit mandatory schema fields. Treating raw model responses as trusted application data risks runtime crashes, data corruption, and downstream security issues.
- **Decision**: 
  1. Never treat unvalidated model responses as trusted objects. All structured outputs must be parsed and strictly validated against Pydantic schema models via `StructuredOutputValidator`.
  2. Implement robust JSON substring extraction: strip markdown code blocks (````json ... ````), clean leading/trailing conversational text, and scan outer bracket boundaries.
  3. Support bounded schema repair: on `StructuredOutputValidationError`, the gateway can trigger up to `max_retries` attempts, supplying precise validation error feedback back to the model for self-correction.
  4. Classify validation failures distinctly from network or timeout errors, and record `RESPONSE_VALIDATION_COMPLETED` and `MODEL_RETRY_TRIGGERED` audit events.
- **Consequences**:
  - Positive: Guarantees type safety across the entire application domain; resilient to minor formatting quirks of open-weights local models; transparent error classification.
  - Negative: May add retry latency when a model initially outputs malformed JSON.
