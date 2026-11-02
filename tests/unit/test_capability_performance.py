"""Performance and Resource Bounds Tests for the Capability Catalog (Milestone 2F.1)."""

from __future__ import annotations

import json
import time

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities import CapabilityCatalog, CapabilityQuery


class TestCapabilityPerformanceAndResourceBounds:
    """Measures latency, memory footprint, and serialization token budget."""

    def test_catalog_initialization_latency(self) -> None:
        """Verify that catalog loads all built-in capabilities in reasonable time (<= 300ms)."""
        # Warmup
        _ = CapabilityCatalog(auto_load_builtins=True)

        # Timed run
        start = time.perf_counter()
        catalog = CapabilityCatalog(auto_load_builtins=True)
        duration_ms = (time.perf_counter() - start) * 1000.0

        assert catalog.count() >= 30
        assert duration_ms < 300.0, (
            f"Catalog initialization exceeded threshold: {duration_ms:.2f}ms"
        )

    def test_stage_a_discovery_latency_under_10ms(self) -> None:
        """Verify that Stage A coarse candidate filtering completes in <= 10ms."""
        catalog = CapabilityCatalog(auto_load_builtins=True)
        query = CapabilityQuery(
            domain="financial",
            format="pdf",
            operations=["extract_table_data"],
            max_autonomy_level=AutonomyLevel.LEVEL_2,
        )

        # Warmup
        _ = catalog.discover(query)

        start = time.perf_counter()
        candidates = catalog.discover(query)
        duration_ms = (time.perf_counter() - start) * 1000.0

        assert len(candidates) > 0
        assert duration_ms < 10.0, (
            f"Stage A discovery latency exceeded 10ms threshold: {duration_ms:.2f}ms"
        )

    def test_candidate_token_footprint_under_200_tokens(self) -> None:
        """Verify that Stage A candidate cards consume <= 200 tokens (~800 characters) each."""
        catalog = CapabilityCatalog(auto_load_builtins=True)
        query = CapabilityQuery(max_autonomy_level=AutonomyLevel.LEVEL_2)
        candidates = catalog.discover(query)

        for cand in candidates:
            serialized_json = cand.model_dump_json()
            # Approx 4 characters per token heuristic
            approx_tokens = len(serialized_json) / 4.0
            assert approx_tokens <= 200.0, (
                f"Candidate '{cand.capability_id}' exceeded 200 tokens: {approx_tokens:.1f} tokens"
            )

    def test_full_descriptor_serialization_size_bounded(self) -> None:
        """Verify that full descriptors serialize cleanly and stay within memory bounds."""
        catalog = CapabilityCatalog(auto_load_builtins=True)

        for desc in catalog.list_descriptors():
            payload = json.dumps(desc.model_dump())
            assert len(payload) < 10240, (
                f"Descriptor '{desc.capability_id}' exceeded 10KB size limit"
            )

    def test_dynamic_context_budget_calculation(self) -> None:
        """Verify that token budgets are dynamically derived from model specs, not hardcoded."""
        from docagent.capabilities import calculate_discovery_token_budget

        # Small local model (4K context)
        b4k = calculate_discovery_token_budget(4096)
        assert b4k >= 200  # Enforces safe minimum floor

        # Standard local model (8K context)
        b8k = calculate_discovery_token_budget(8192)
        assert b8k == 8192 - 5120

        # Mid-size local model (32K context)
        b32k = calculate_discovery_token_budget(32768)
        assert b32k == 32768 - 5120

    def test_token_budget_and_max_candidates_truncation(self) -> None:
        """Verify that Stage A respects both token_budget and max_candidates limits."""
        catalog = CapabilityCatalog(auto_load_builtins=True)

        # max_candidates cap
        q_max = CapabilityQuery(max_candidates=3)
        cands_max = catalog.discover(q_max)
        assert len(cands_max) == 3

        # token_budget cap
        q_budget = CapabilityQuery(token_budget=160)
        cands_budget = catalog.discover(q_budget)
        assert 1 <= len(cands_budget) <= 2
        total_tokens = sum(len(c.model_dump_json()) / 4.0 for c in cands_budget)
        assert total_tokens <= 250.0

    def test_synthetic_large_inventory_scale_and_stability(self) -> None:
        """Evaluate discovery performance and stable ordering across 150 synthetic capabilities."""
        from docagent.capabilities.models import CapabilityCategory, CapabilityDescriptor

        catalog = CapabilityCatalog(auto_load_builtins=False)

        # Register 150 synthetic capabilities across various categories and domains
        for i in range(150):
            dom = "financial" if i % 2 == 0 else "legal"
            desc = CapabilityDescriptor(
                capability_id=f"synthetic_tool_{i:03d}",
                name=f"Synthetic Tool {i:03d}",
                version="1.0.0",
                category=CapabilityCategory.DOCUMENT_TOOL,
                description=f"Synthetic document analysis capability number {i:03d}",
                applicability=[dom],
                supported_formats=["pdf", "application/pdf"],
                autonomy_level=AutonomyLevel.LEVEL_1,
            )
            catalog.register_descriptor(desc)

        assert catalog.count() == 150

        # Timed discovery across 150 items
        query = CapabilityQuery(domain="financial", format="pdf")
        start = time.perf_counter()
        candidates = catalog.discover(query)
        duration_ms = (time.perf_counter() - start) * 1000.0

        # Scale assertions
        assert len(candidates) == 75  # Exactly the 75 financial tools
        assert duration_ms < 30.0, f"Discovery across 150 items took {duration_ms:.2f}ms (> 30ms)"

        # Stability assertions: verify scores are descending and names are ascending on equal score
        for j in range(len(candidates) - 1):
            assert candidates[j].relevance_score >= candidates[j + 1].relevance_score
            if candidates[j].relevance_score == candidates[j + 1].relevance_score:
                assert candidates[j].name <= candidates[j + 1].name
