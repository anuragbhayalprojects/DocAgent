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
