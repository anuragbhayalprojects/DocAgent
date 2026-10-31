# ADR-0022: PDF Inspection, Rendering, and Licensing Compliance Strategy

## Context
Document intelligence agents rely heavily on PDF parsing, structural inspection, and raster page rendering. In the Python ecosystem:
- **PyMuPDF (`fitz`):** High performance, but licensed under **GNU AGPL-3.0** (or proprietary commercial license from Artifex). AGPL-3.0 is a strict copyleft license requiring source disclosure for network services, posing severe legal and compliance obstacles for commercial and enterprise adopters of DocAgent.
- **pypdfium2:** Python bindings for Google's PDFium engine, licensed permissively under **Apache-2.0** and **BSD-3-Clause**.
- **Pure-Python Parsing:** Standard library binary stream parsing conforming to ISO 32000-1.

DocAgent requires an architectural strategy that guarantees legal safety, zero mandatory copyleft liabilities, and resilient runtime behavior.

## Decision
1. **AGPL-Free Foundation:**
   - DocAgent strictly forbids mandatory dependencies licensed under AGPL or proprietary commercial terms in its core package.
   - Any dependency on `pymupdf` (GNU AGPL-3.0) is removed from `pyproject.toml` and lockfiles.
   - All core metadata inspection, cryptographic hashing, and modality detection operate with zero native C dependencies using pure-Python ISO 32000-1 binary parsing.

2. **Permissive Page Rendering Strategy:**
   - Primary rendering adapter: Permissively licensed `pypdfium2>=0.40.0` (dual-licensed under Apache-2.0 and BSD-3-Clause, with upstream Google PDFium under BSD-3-Clause), completely eliminating AGPL copyleft liability.
   - Declared as optional extra dependencies `pdf = ["pypdfium2>=0.40.0"]` and `all = ["pypdfium2>=0.40.0"]` in `pyproject.toml`.
   - Attribution compliance: DocAgent includes standard Apache-2.0 and BSD-3-Clause attribution notices for PDFium / pypdfium2 components.
   - Deterministic Fallback: When `pypdfium2` or other rendering backends are not present, `PDFRenderer` provides a deterministic binary PPM rasterizer fallback to ensure testability and continuous operation in resource-constrained environments.

3. **Modality Detection Architecture:**
   - PDF structure detection (page count, encryption, font dictionaries, text rendering operators, image XObjects) is implemented in `PDFModalityDetector` using standard binary scanning.
   - Modality classifies documents into `DIGITAL`, `SCANNED`, `MIXED`, or `UNKNOWN` with zero external library overhead and bounded stream decompression.

## Consequences
- **Positive:** Full license compliance for commercial and enterprise deployments with zero AGPL risks.
- **Positive:** Reliable execution in headless, locked-down, and air-gapped environments without compilation issues.
- **Negative:** Full rasterization of complex PDF vector art without PDFium requires the optional `pypdfium2` dependency.
