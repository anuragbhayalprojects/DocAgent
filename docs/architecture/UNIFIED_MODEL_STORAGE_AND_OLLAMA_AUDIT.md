# DocAgent: Unified Model Storage & Ollama Inference Integration

**Audit Date:** 2026-11-05  
**Hardware Environment:** Apple Silicon M5 (16 GB Unified Memory)  
**Host Operating System:** macOS (Darwin 24.3.0)  
**Inference Server:** Local Ollama Daemon (`http://127.0.0.1:11434`)  

---

## 1. Executive Summary

This audit confirms that **all local AI and document intelligence models are stored in centralized, system-wide directories** rather than being duplicated across individual project repositories (`Document_Intelligence_OS` and `DocAgent`). 

Furthermore, the **Ollama server on loopback (`http://127.0.0.1:11434`)** serves as the unified LLM inference runtime. The **Qwen 2.5** and **Gemma 3** models previously downloaded for `Document_Intelligence_OS` have been verified, mapped to DocAgent's capability registry, and connected directly to DocAgent's `ModelGateway` and `PipelineAPIService` with zero redundant downloads.

---

## 2. Centralized Model Storage Architecture

All models are partitioned across three standardized locations on the local system:

```
/Users/anurag/
├── .ollama/models/                     # 9.3 GB (Centralized LLM Storage)
│   ├── blobs/                          # Deduplicated model weights (GGUF)
│   └── manifests/registry.ollama.ai/   # Model descriptors (Qwen 2.5, Gemma 3)
│
├── .cache/huggingface/                 # 1.3 GB (Vision & Layout AI Weights)
│   └── hub/models--datalab-to--surya-ocr-2.5-gguf/
│       ├── surya-2.5.gguf              # 1.18 GB (Layout analysis & reading order)
│       └── surya-2.5-mmproj.gguf       # 207 MB (Multimodal visual projector)
│
└── Library/Caches/datalab/             # 262 MB (Document Pipeline Models)
    └── models/ocr_error_detection/     # Marker OCR error correction weights
```

### Storage Inventory Summary
| Component | Storage Path | Size | Managed By | Shared Projects |
| :--- | :--- | :--- | :--- | :--- |
| **LLMs (Qwen, Gemma)** | `~/.ollama/models` | 9.3 GB | Ollama Server | `DocAgent`, `Document_Intelligence_OS` |
| **Surya Document AI** | `~/.cache/huggingface` | 1.3 GB | Hugging Face Hub | `DocAgent`, Datalab pipelines |
| **Marker Pipeline** | `~/Library/Caches/datalab` | 262 MB | Datalab Cache | `DocAgent`, Marker converters |

**Zero Duplication Guarantee:** Neither `Document_Intelligence_OS` nor `DocAgent` store GGUF or transformer weight files within their git repositories. Both projects resolve models through either the local Ollama server (`http://127.0.0.1:11434`) or standard system cache paths (`HF_HOME`, `DATALAB_CACHE_DIR`).

---

## 3. Ollama Server & Pre-Downloaded Models Verification

### Running Server Status
The Ollama server is running locally as a background service:
- **Endpoint:** `http://127.0.0.1:11434`
- **Daemon Health Latency:** 19.7 ms
- **Service Management:** `brew services start ollama` or `ollama serve`

### Reused Pre-Downloaded Models
The models downloaded for the previous project `Document_Intelligence_OS` (`/Users/anurag/Projects/Document_Intelligence_OS/config/model.json`) were inventoried directly via `http://127.0.0.1:11434/api/tags`:

1. **`qwen2.5:7b-instruct`** (4.4 GB, Parameter: 7.6B, Quantization: Q4_K_M, Context: 32,768 tokens)
   - Aliases: `qwen2.5:7b`, `qwen2.5:7b-instruct-q4_K_M`
   - Primary capabilities: General reasoning, structured JSON extraction, financial summarisation, Q&A.
   - Tested inference latency: **423.7 ms** ("DocAgent Ready").

2. **`qwen2.5:3b-instruct`** (1.8 GB, Parameter: 3.1B, Quantization: Q4_K_M, Context: 32,768 tokens)
   - Aliases: `qwen2.5:3b`, `qwen2.5:3b-instruct-q4_K_M`
   - Primary capabilities: Fast classification, taxonomy routing, lightweight tabular extraction.

3. **`gemma3:4b`** (3.1 GB, Parameter: 3.9B, Quantization: Q4_K_M, Context: 131,072 tokens)
   - Primary capabilities: Long-context general reasoning, native multimodal vision inspection, summarisation.
   - Tested inference latency: **2,342.2 ms** ("DocAgent Ready").

---

## 4. DocAgent Model Gateway Integration

DocAgent's architecture cleanly bridges to Ollama through its modular `ModelGateway`:

1. **Authoritative Registry (`config/models/registry.yaml`):**
   - Updated to declare `qwen2.5:7b-instruct`, `qwen2.5:3b-instruct`, and `gemma3:4b` alongside legacy aliases.
   - Capability preferences configured with Ollama as primary local provider across reasoning, vision, extraction, and Q&A.
2. **Local Loopback Boundary (`src/docagent/models/providers/ollama.py`):**
   - Enforces that requests are strictly dispatched to loopback (`127.0.0.1` / `localhost`), adhering to the local-first architectural boundary.
3. **Application Service Wiring (`src/docagent/api/service.py`):**
   - `PipelineAPIService` initializes `ModelGateway` targeting Ollama.
   - `chat_with_document()` uses Ollama (`qwen2.5:7b-instruct` / `gemma3:4b`) to synthesize evidence-grounded answers citing exact page numbers and bounding boxes, with graceful fallback to deterministic quotations when loopback is inaccessible or offline.
4. **API Endpoints (`src/docagent/api/routes.py`):**
   - `GET /api/v1/models`: Lists registered models, capabilities, and context windows.
   - `GET /api/v1/models/health`: Reports live health status and model enumeration from the Ollama daemon.

---

## 5. Automated Verification Tooling

A dedicated verification utility has been established at `scripts/verify_models.py`. Developers and CI environments can run:

```bash
.venv/bin/python scripts/verify_models.py
```

### Sample Output:
```text
======================================================================
  DocAgent Unified Model Storage & Ollama Inference Verification
======================================================================

[1] Centralized Model Storage Audit:
  • ollama_models_dir      : FOUND     | Size:    9.3 GB | Path: /Users/anurag/.ollama/models
  • huggingface_cache_dir  : FOUND     | Size:    1.3 GB | Path: /Users/anurag/.cache/huggingface
  • datalab_cache_dir      : FOUND     | Size:  262.0 MB | Path: /Users/anurag/Library/Caches/datalab

[2] Ollama Inference Server Check (http://127.0.0.1:11434):
  ✔ Ollama daemon online (latency: 19.7ms)

  Available Models in Ollama:
   - qwen2.5:3b-instruct-q4_K_M   | Size:   1.8 GB | Param:  3.1B | Quant: Q4_K_M  | Context: 32768
   - qwen2.5:7b-instruct-q4_K_M   | Size:   4.4 GB | Param:  7.6B | Quant: Q4_K_M  | Context: 32768
   - qwen2.5:3b-instruct          | Size:   1.8 GB | Param:  3.1B | Quant: Q4_K_M  | Context: 32768
   - qwen2.5:7b-instruct          | Size:   4.4 GB | Param:  7.6B | Quant: Q4_K_M  | Context: 32768
   - gemma3:4b                    | Size:   3.1 GB | Param:  3.9B | Quant: Q4_K_M  | Context: 131072
   - qwen2.5:7b                   | Size:   4.4 GB | Param:  7.6B | Quant: Q4_K_M  | Context: 32768
   - qwen2.5:3b                   | Size:   1.8 GB | Param:  3.1B | Quant: Q4_K_M  | Context: 32768

[3] Model Inference Latency & Functional Verification:
  Testing 'qwen2.5:7b-instruct'... ✔ Success (423.7ms) -> "DocAgent Ready"
  Testing 'gemma3:4b'... ✔ Success (2342.2ms) -> "DocAgent Ready"

======================================================================
  Verification Complete: Local models and Ollama server ready.
======================================================================
```

---

## 6. Regression Testing Status

- **Total Test Suite:** 771 tests passing (`tests/unit/` and `tests/integration/`).
- **Targeted Gateway Tests:**
  - `tests/unit/test_model_registry.py`: 4/4 passing
  - `tests/unit/test_model_router.py`: 6/6 passing
  - `tests/unit/test_model_gateway_contracts.py`: 7/7 passing
  - `tests/integration/test_model_gateway_integration.py`: 7/7 passing
  - `tests/integration/test_ollama_model_gateway_integration.py`: 4/4 passing
  - `tests/unit/test_api_application_endpoints.py`: 14/14 passing
  - `tests/unit/test_pipeline_api.py`: 13/13 passing
- **Live Grounded Chat Test:** Verified end-to-end synthesis using `startup_founders_sha.pdf` (`doc_b94e6b7d7915f5ef`) with mode `ollama_grounded`.
- **Knowledge Graph:** Graphify AST updated (`7,637 nodes`, `19,971 edges`, `284 communities`).
