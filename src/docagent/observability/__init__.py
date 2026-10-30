"""DocAgent Observability & Audit.

Responsibilities:
- Structured logging, metrics, and trace recording
- Resource consumption monitoring (memory, CPU, latency)
- Audit trail maintenance
- Strict privacy guardrail: Never logs private chain-of-thought,
  raw confidential documents, or secrets
"""

from docagent.observability.events import EventRecorder, EventTypes

__all__ = ["EventRecorder", "EventTypes"]
