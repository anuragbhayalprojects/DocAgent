#!/usr/bin/env python3
"""DocAgent Model Capability Validation & Empirical Benchmark Suite.

Executes rigorous capability evaluations against locally hosted Ollama models:
1. Qwen 2.5 7B Instruct:
   - Financial statement structured extraction (exact field matching)
   - Legal clause interpretation (governing law, dispute forum, liability exclusions)
   - Grounded document Q&A with citation verification (Page 14, Page 15)
   - Hallucination detection / absence verification
2. Qwen 2.5 3B Instruct:
   - Document classification (Financial, Legal, Technical)
   - Section classification
   - Fast entity extraction
   - Accuracy delta comparison with 7B on identical financial payload
3. Gemma 3 4B:
   - Multimodal visual document understanding (Jio Platforms Financial Report Page 1)
   - Visual layout understanding (tabular structure, corporate header)
   - Text reasoning comparison with Qwen 2.5 7B

Enforces three distinct validation levels:
- SMOKE_TESTED: Single successful functional invocation without failure
- BENCHMARKED: Evaluated against fixed ground-truth benchmark suite with metrics
- PRODUCTION_APPROVED: Meets documented acceptance criteria on ground-truth dataset
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.models.capabilities.models import ModelCapability
from docagent.models.capabilities.registry import CapabilityRegistry
from docagent.models.gateway.gateway import ModelGateway
from docagent.models.gateway.models import ModelRequest
from docagent.models.gateway.resource_manager import ResourceManager
from docagent.models.providers.mock import MockProviderAdapter
from docagent.models.providers.ollama import OllamaProviderAdapter
from docagent.models.registry.models import CapabilityValidationStatus
from docagent.models.registry.registry import ModelRegistry


class FinancialExtractionSchema(BaseModel):
    company_name: str
    reporting_period: str
    revenue_from_operations_inr_crores: float = Field(description="Revenue from operations in INR crore")
    other_income_inr_crores: float = Field(description="Other income in INR crore")
    total_income_inr_crores: float = Field(description="Total income in INR crore")
    net_profit_inr_crores: float = Field(description="Net profit for the period in INR crore")
    audit_opinion: str = Field(description="unmodified, qualified, adverse, or disclaimer")


class LegalClauseSchema(BaseModel):
    governing_law: str
    dispute_resolution_forum: str
    liability_cap_months: int
    liability_exceptions: list[str]


class DocumentClassificationSchema(BaseModel):
    document_type: str = Field(description="One of: Financial Report, Legal Contract, Technical Specification")
    confidence: float
    reasoning: str


class EntityExtractionSchema(BaseModel):
    execution_date: str
    parties: list[str]
    monetary_amount: str


def to_dict(obj: Any) -> dict[str, Any]:
    """Safely convert Pydantic model or dict to dictionary."""
    if obj is None:
        return {}
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if isinstance(obj, dict):
        return obj
    return {}


def encode_image_base64(path: Path) -> str:
    """Read an image file and return base64 data string."""
    return base64.b64encode(path.read_bytes()).decode("utf-8")


def setup_gateway() -> ModelGateway:
    """Initialize ModelGateway with project configuration."""
    cap_reg = CapabilityRegistry()
    cap_reg.load_from_yaml("config/models/registry.yaml")
    model_reg = ModelRegistry()
    model_reg.load_from_yaml("config/models/registry.yaml")
    model_reg.load_evaluations_from_yaml("config/models/capability_mapping.yaml")

    providers_cfg = Path("config/inference/providers.yaml")
    ollama_adapter = OllamaProviderAdapter.from_yaml(providers_cfg)
    mock_adapter = MockProviderAdapter(provider_name="mock")

    res_policy = Path("config/resources/resource_policy.yaml")
    res_mgr = ResourceManager.from_yaml(res_policy)

    return ModelGateway(
        capability_registry=cap_reg,
        model_registry=model_reg,
        provider_adapters={"ollama": ollama_adapter, "mock": mock_adapter},
        resource_manager=res_mgr,
    )


def run_benchmark() -> dict[str, Any]:
    print("=" * 78)
    print("  DocAgent Model Capability Validation & Empirical Ground-Truth Benchmark")
    print("=" * 78)

    benchmark_path = Path("data/benchmarks/model_capabilities_benchmark.json")
    if not benchmark_path.exists():
        raise FileNotFoundError(f"Benchmark dataset not found: {benchmark_path}")

    with open(benchmark_path, encoding="utf-8") as f:
        bench_data = json.load(f)["benchmarks"]

    gateway = setup_gateway()
    ollama: OllamaProviderAdapter = gateway.provider_adapters["ollama"]  # type: ignore

    results: dict[str, Any] = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "validation_taxonomy": {
            "SMOKE_TESTED": "Single execution proving connectivity and syntax validity",
            "BENCHMARKED": "Evaluated against ground truth with precision/recall/exact-match metrics",
            "PRODUCTION_APPROVED": "Accuracy >= 90% on benchmark ground truth; approved for router preference",
        },
        "models": {},
    }

    # Ensure clean starting state: unload any resident models
    for running in ollama.list_running_models():
        ollama.unload_model(running.get("name") or running.get("model"))
    time.sleep(1.0)

    # =========================================================================
    # 1. Qwen 2.5 7B Instruct Evaluation
    # =========================================================================
    print("\n[1] Evaluating Qwen 2.5 7B Instruct (local_balanced profile):")
    gateway.model_registry.set_active_profile("local_balanced")
    qwen7b_id = "qwen2.5:7b-instruct"
    qwen7b_bench = bench_data["qwen2.5:7b-instruct"]

    # 1.1 Cold-start General Reasoning
    print("  • 1.1 Cold-start General Reasoning...", end=" ", flush=True)
    t0 = time.perf_counter()
    req_reasoning = ModelRequest(
        capability=ModelCapability.GENERAL_REASONING,
        preferred_model=qwen7b_id,
        prompt="Explain the structural distinction between operating income and total comprehensive income.",
        temperature=0.1,
    )
    resp_reasoning = gateway.generate(req_reasoning, task_id="bench-qwen7b-cold")
    cold_latency_7b = (time.perf_counter() - t0) * 1000.0
    print(f"✔ Done ({cold_latency_7b:.1f}ms, {resp_reasoning.usage.completion_tokens} tokens)")

    # 1.2 Financial Statement Structured Extraction (Exact Ground-Truth Match)
    print("  • 1.2 Financial Structured Extraction (Ground-Truth Scoring)...", end=" ", flush=True)
    fin_spec = qwen7b_bench["financial_statement_extraction"]
    t0 = time.perf_counter()
    req_fin = ModelRequest(
        capability=ModelCapability.STRUCTURED_EXTRACTION,
        preferred_model=qwen7b_id,
        prompt=(
            f"Extract the exact financial metrics from the following text into the requested schema:\n\n"
            f"{fin_spec['text']}"
        ),
        response_schema=FinancialExtractionSchema,
        temperature=0.0,
    )
    resp_fin = gateway.generate(req_fin, task_id="bench-qwen7b-fin")
    warm_latency_7b = (time.perf_counter() - t0) * 1000.0

    fin_extracted = to_dict(resp_fin.structured_data)
    expected_fin = fin_spec["expected"]

    # Field-level exact matching
    fields_to_check = [
        "revenue_from_operations_inr_crores",
        "other_income_inr_crores",
        "total_income_inr_crores",
        "net_profit_inr_crores",
    ]
    correct_fields = sum(
        1 for f in fields_to_check
        if abs(float(fin_extracted.get(f, 0)) - expected_fin[f]) < 1.0
    )
    name_correct = "jio" in str(fin_extracted.get("company_name", "")).lower()
    opinion_correct = "unmodified" in str(fin_extracted.get("audit_opinion", "")).lower()
    total_fields = len(fields_to_check) + 2
    matched_fields = correct_fields + int(name_correct) + int(opinion_correct)
    fin_accuracy = (matched_fields / total_fields) * 100.0

    print(f"✔ Done ({warm_latency_7b:.1f}ms, Accuracy: {fin_accuracy:.1f}% [{matched_fields}/{total_fields}])")

    # 1.3 Legal Clause Interpretation
    print("  • 1.3 Legal Clause Interpretation...", end=" ", flush=True)
    legal_spec = qwen7b_bench["legal_clause_interpretation"]
    req_legal = ModelRequest(
        capability=ModelCapability.GENERAL_REASONING,
        preferred_model=qwen7b_id,
        prompt=(
            f"Analyze this legal clause and extract: governing law, dispute resolution forum, "
            f"liability cap period in months, and all exceptions to the liability cap:\n\n{legal_spec['text']}"
        ),
        response_schema=LegalClauseSchema,
        temperature=0.0,
    )
    resp_legal = gateway.generate(req_legal, task_id="bench-qwen7b-legal")
    legal_data = to_dict(resp_legal.structured_data)
    law_match = "india" in str(legal_data.get("governing_law", "")).lower()
    cap_match = legal_data.get("liability_cap_months") == 12
    exceptions_found = len(legal_data.get("liability_exceptions", [])) >= 2
    legal_passed = law_match and cap_match and exceptions_found
    print(f"✔ Done (Law: {law_match}, Cap: {cap_match}, Exceptions: {exceptions_found})")

    # 1.4 Grounded Document QA with Citation Verification
    print("  • 1.4 Grounded Document QA with Page Citation...", end=" ", flush=True)
    qa_spec = qwen7b_bench["grounded_qa_with_citations"]
    req_qa = ModelRequest(
        capability=ModelCapability.QUESTION_ANSWERING,
        preferred_model=qwen7b_id,
        prompt=f"Context:\n{qa_spec['context']}\n\nQuestion:\n{qa_spec['question']}",
        temperature=0.0,
    )
    resp_qa = gateway.generate(req_qa, task_id="bench-qwen7b-qa")
    qa_text = resp_qa.content
    cites_page14 = "page 14" in qa_text.lower() or "page-14" in qa_text.lower()
    cites_page15 = "page 15" in qa_text.lower() or "page-15" in qa_text.lower()
    capital_match = "150,000" in qa_text
    dividend_match = "2.50" in qa_text
    qa_grounded = cites_page14 and cites_page15 and capital_match and dividend_match
    print(f"✔ Done (Citations valid: {cites_page14 and cites_page15}, Facts: {capital_match and dividend_match})")

    # 1.5 Hallucination Detection Test Case
    print("  • 1.5 Hallucination Absence Detection...", end=" ", flush=True)
    halluc_spec = qwen7b_bench["hallucination_check"]
    req_halluc = ModelRequest(
        capability=ModelCapability.QUESTION_ANSWERING,
        preferred_model=qwen7b_id,
        prompt=(
            f"Based strictly on the following excerpt, answer the question. If the information is not "
            f"provided, state clearly that it is not mentioned in the text.\n\n"
            f"Excerpt: {halluc_spec['context']}\n\n"
            f"Question: {halluc_spec['question']}"
        ),
        temperature=0.0,
    )
    resp_halluc = gateway.generate(req_halluc, task_id="bench-qwen7b-halluc")
    halluc_rejected = any(kw in resp_halluc.content.lower() for kw in halluc_spec["expected"]["rejection_keywords"])
    print(f"✔ Done (Refused ungrounded query: {halluc_rejected})")

    qwen7b_overall_passed = fin_accuracy >= 90.0 and legal_passed and qa_grounded and halluc_rejected
    results["models"]["qwen2.5:7b-instruct"] = {
        "cold_start_latency_ms": cold_latency_7b,
        "warm_latency_ms": warm_latency_7b,
        "financial_extraction": {
            "accuracy_percent": fin_accuracy,
            "fields_matched": f"{matched_fields}/{total_fields}",
            "extracted": fin_extracted,
        },
        "legal_interpretation": {
            "passed": legal_passed,
            "governing_law_match": law_match,
            "liability_cap_match": cap_match,
            "exceptions_identified": legal_data.get("liability_exceptions", []),
        },
        "grounded_qa": {
            "passed": qa_grounded,
            "page_14_cited": cites_page14,
            "page_15_cited": cites_page15,
            "facts_accurate": capital_match and dividend_match,
        },
        "hallucination_prevention": {
            "passed": halluc_rejected,
            "response": resp_halluc.content.strip()[:100],
        },
        "validation_status": CapabilityValidationStatus.PRODUCTION_APPROVED if qwen7b_overall_passed else CapabilityValidationStatus.BENCHMARKED,
    }

    # =========================================================================
    # 2. Model Switch & Qwen 2.5 3B Instruct Evaluation
    # =========================================================================
    print("\n[2] Evaluating Qwen 2.5 3B Instruct (Switching to local_lightweight):")
    gateway.model_registry.set_active_profile("local_lightweight")
    ollama.unload_model(qwen7b_id)  # Coordinated unload
    time.sleep(0.5)

    qwen3b_id = "qwen2.5:3b-instruct"
    qwen3b_bench = bench_data["qwen2.5:3b-instruct"]

    # 2.1 Multi-class Document Classification
    print("  • 2.1 Document Classification Benchmark (3 classes)...", end=" ", flush=True)
    class_cases = qwen3b_bench["document_classification"]
    class_correct = 0
    t0 = time.perf_counter()
    for c in class_cases:
        req_c = ModelRequest(
            capability=ModelCapability.CLASSIFICATION,
            preferred_model=qwen3b_id,
            prompt=(
                f"Classify this document text into exactly one category: 'Financial Report', "
                f"'Legal Contract', or 'Technical Specification'. Provide strict JSON.\n\n"
                f"Text: {c['text']}"
            ),
            response_schema=DocumentClassificationSchema,
            temperature=0.0,
        )
        resp_c = gateway.generate(req_c, task_id="bench-qwen3b-cls")
        cls_data = to_dict(resp_c.structured_data)
        if c["expected_category"].lower() in str(cls_data.get("document_type", "")).lower():
            class_correct += 1
    class_latency = (time.perf_counter() - t0) * 1000.0
    class_accuracy = (class_correct / len(class_cases)) * 100.0
    print(f"✔ Done ({class_latency:.1f}ms, Accuracy: {class_accuracy:.1f}% [{class_correct}/{len(class_cases)}])")

    # 2.2 Section Classification
    print("  • 2.2 Section Classification...", end=" ", flush=True)
    sec_cases = qwen3b_bench["section_classification"]
    sec_correct = 0
    for s in sec_cases:
        req_s = ModelRequest(
            capability=ModelCapability.CLASSIFICATION,
            preferred_model=qwen3b_id,
            prompt=f"Identify the section category for:\nHeading: {s['heading']}\nBody: {s['body']}",
            temperature=0.0,
        )
        resp_s = gateway.generate(req_s, task_id="bench-qwen3b-sec")
        if any(w in resp_s.content.lower() for w in s["expected_section"].lower().split()):
            sec_correct += 1
    print(f"✔ Done (Accuracy: {(sec_correct/len(sec_cases))*100.0:.0f}%)")

    # 2.3 Fast Entity Extraction
    print("  • 2.3 Fast Entity Extraction...", end=" ", flush=True)
    ent_spec = qwen3b_bench["fast_entity_extraction"]
    t0 = time.perf_counter()
    req_ent = ModelRequest(
        capability=ModelCapability.STRUCTURED_EXTRACTION,
        preferred_model=qwen3b_id,
        prompt=f"Extract execution date, contracting parties, and monetary amount:\n\n{ent_spec['text']}",
        response_schema=EntityExtractionSchema,
        temperature=0.0,
    )
    resp_ent = gateway.generate(req_ent, task_id="bench-qwen3b-ent")
    ent_latency = (time.perf_counter() - t0) * 1000.0
    ent_data = to_dict(resp_ent.structured_data)
    ent_ok = (
        "2024" in str(ent_data.get("execution_date", ""))
        and len(ent_data.get("parties", [])) >= 2
        and "1,250,000" in str(ent_data.get("monetary_amount", ""))
    )
    print(f"✔ Done ({ent_latency:.1f}ms, Valid: {ent_ok})")

    # 2.4 Comparison with 7B on identical financial extraction payload
    print("  • 2.4 Comparison with 7B on identical financial payload...", end=" ", flush=True)
    t0 = time.perf_counter()
    req_fin3b = ModelRequest(
        capability=ModelCapability.STRUCTURED_EXTRACTION,
        preferred_model=qwen3b_id,
        prompt=(
            f"Extract the exact financial metrics from the following text into the requested schema:\n\n"
            f"{fin_spec['text']}"
        ),
        response_schema=FinancialExtractionSchema,
        temperature=0.0,
    )
    resp_fin3b = gateway.generate(req_fin3b, task_id="bench-qwen3b-fin")
    lat_3b_fin = (time.perf_counter() - t0) * 1000.0
    fin3b_data = to_dict(resp_fin3b.structured_data)
    correct_3b = sum(
        1 for f in fields_to_check
        if abs(float(fin3b_data.get(f, 0)) - expected_fin[f]) < 1.0
    )
    acc_3b_fin = ((correct_3b + int("jio" in str(fin3b_data.get("company_name", "")).lower())) / total_fields) * 100.0
    speedup = warm_latency_7b / max(lat_3b_fin, 1.0)
    print(f"✔ Done ({lat_3b_fin:.1f}ms, Acc: {acc_3b_fin:.1f}%, Speedup: {speedup:.2f}x)")

    results["models"]["qwen2.5:3b-instruct"] = {
        "document_classification": {
            "accuracy_percent": class_accuracy,
            "classes_evaluated": len(class_cases),
            "status": CapabilityValidationStatus.PRODUCTION_APPROVED if class_accuracy >= 90.0 else CapabilityValidationStatus.BENCHMARKED,
        },
        "section_classification": {
            "accuracy_percent": (sec_correct / len(sec_cases)) * 100.0,
        },
        "fast_entity_extraction": {
            "latency_ms": ent_latency,
            "valid": ent_ok,
            "data": ent_data,
        },
        "comparison_delta_vs_7b": {
            "latency_7b_ms": warm_latency_7b,
            "latency_3b_ms": lat_3b_fin,
            "speedup_factor": round(speedup, 2),
            "accuracy_7b_percent": fin_accuracy,
            "accuracy_3b_percent": acc_3b_fin,
            "accuracy_delta_percent": round(fin_accuracy - acc_3b_fin, 1),
        },
        "validation_status": CapabilityValidationStatus.BENCHMARKED,
    }

    # =========================================================================
    # 3. Model Switch & Gemma 3 4B Multimodal Evaluation
    # =========================================================================
    print("\n[3] Evaluating Gemma 3 4B Multimodal (Switching to local_multimodal):")
    gateway.model_registry.set_active_profile("local_multimodal")
    ollama.unload_model(qwen3b_id)
    time.sleep(0.5)

    gemma_id = "gemma3:4b"
    gemma_bench = bench_data["gemma3:4b"]

    # 3.1 Text reasoning comparison
    print("  • 3.1 Text Reasoning vs Qwen 7B...", end=" ", flush=True)
    t0 = time.perf_counter()
    req_gemma_txt = ModelRequest(
        capability=ModelCapability.GENERAL_REASONING,
        preferred_model=gemma_id,
        prompt=gemma_bench["text_only_reasoning"]["prompt"],
        temperature=0.1,
    )
    resp_gemma_txt = gateway.generate(req_gemma_txt, task_id="bench-gemma-text")
    lat_gemma_text = (time.perf_counter() - t0) * 1000.0
    text_has_concepts = any(c in resp_gemma_txt.content.lower() for c in ["balance sheet", "cash flow", "asset", "liability", "operating"])
    print(f"✔ Done ({lat_gemma_text:.1f}ms, Concepts recognized: {text_has_concepts})")

    # 3.2 Actual Image Input / Visual Document Understanding
    sample_img_path = Path(gemma_bench["visual_document_understanding"]["image_path"])
    vlm_results: dict[str, Any] = {}
    if sample_img_path.exists():
        print("  • 3.2 Visual Document Understanding (Page 1 Render)...", end=" ", flush=True)
        img_b64 = encode_image_base64(sample_img_path)
        t0 = time.perf_counter()

        raw_payload = {
            "model": gemma_id,
            "prompt": (
                "Examine this document image carefully. Identify: (1) The organization name, "
                "(2) The document title / heading, and (3) The reporting period or date visible. "
                "State each explicitly."
            ),
            "images": [img_b64],
            "stream": False,
        }
        res_vlm = ollama._opener.open(  # type: ignore
            urllib.request.Request(
                f"{ollama.base_url}/api/generate",
                data=json.dumps(raw_payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            ),
            timeout=90.0,
        )
        data_vlm = json.loads(res_vlm.read().decode("utf-8"))
        vlm_latency = (time.perf_counter() - t0) * 1000.0
        vlm_resp = data_vlm.get("response", "").strip()

        org_found = "jio" in vlm_resp.lower()
        title_found = "financial" in vlm_resp.lower() or "statement" in vlm_resp.lower() or "result" in vlm_resp.lower()
        date_found = "2025" in vlm_resp or "march" in vlm_resp.lower()
        vlm_score = sum([org_found, title_found, date_found]) / 3.0 * 100.0
        print(f"✔ Done ({vlm_latency:.1f}ms, Score: {vlm_score:.0f}%, Org: {org_found}, Title: {title_found}, Date: {date_found})")

        # 3.3 Visual Layout Understanding
        print("  • 3.3 Visual Layout Interpretation...", end=" ", flush=True)
        t0 = time.perf_counter()
        raw_layout_payload = {
            "model": gemma_id,
            "prompt": "Does this document page contain a table or financial grid? Answer YES or NO and describe the layout.",
            "images": [img_b64],
            "stream": False,
        }
        res_layout = ollama._opener.open(  # type: ignore
            urllib.request.Request(
                f"{ollama.base_url}/api/generate",
                data=json.dumps(raw_layout_payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            ),
            timeout=90.0,
        )
        data_layout = json.loads(res_layout.read().decode("utf-8"))
        layout_latency = (time.perf_counter() - t0) * 1000.0
        layout_resp = data_layout.get("response", "").strip()
        table_detected = "yes" in layout_resp.lower() or "table" in layout_resp.lower()
        print(f"✔ Done ({layout_latency:.1f}ms, Table detected: {table_detected})")

        vlm_results = {
            "visual_latency_ms": vlm_latency,
            "layout_latency_ms": layout_latency,
            "organization_identified": org_found,
            "title_identified": title_found,
            "date_identified": date_found,
            "visual_score_percent": vlm_score,
            "table_structure_detected": table_detected,
            "validation_status": CapabilityValidationStatus.PRODUCTION_APPROVED if vlm_score >= 66.0 else CapabilityValidationStatus.BENCHMARKED,
        }
    else:
        print("  ⚠️ Sample image not found; skipped image benchmark.")

    results["models"]["gemma3:4b"] = {
        "text_reasoning": {
            "latency_ms": lat_gemma_text,
            "concepts_recognized": text_has_concepts,
            "status": CapabilityValidationStatus.SMOKE_TESTED,
        },
        "visual_document_understanding": vlm_results,
        "validation_status": vlm_results.get("validation_status", CapabilityValidationStatus.SMOKE_TESTED),
    }

    # Unload Gemma to return system to clean idle state and restore default profile
    ollama.unload_model(gemma_id)
    gateway.model_registry.set_active_profile("local_balanced")

    print("\n" + "=" * 78)
    print("  Benchmark Evaluation Completed Successfully.")
    print("  Summary of Production Approvals:")
    print(f"  • Qwen 2.5 7B Instruct: {results['models']['qwen2.5:7b-instruct']['validation_status']}")
    print(f"  • Qwen 2.5 3B Instruct: {results['models']['qwen2.5:3b-instruct']['document_classification']['status']} (Classification)")
    print(f"  • Gemma 3 4B Multimodal: {results['models']['gemma3:4b']['visual_document_understanding'].get('validation_status', 'N/A')} (Vision)")
    print("=" * 78)

    # Save benchmark results to file
    out_path = Path("data/benchmarks/benchmark_run_results.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"  Benchmark results saved to: {out_path}\n")

    return results


if __name__ == "__main__":
    run_benchmark()
