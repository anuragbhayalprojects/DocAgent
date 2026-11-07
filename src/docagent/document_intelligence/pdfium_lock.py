"""Thread-safe synchronization lock for libpdfium.dylib operations.

libpdfium.dylib uses a global heap and non-thread-safe C++ cross-reference
table parsers. To prevent memory corruption and SIGTRAP / SIGSEGV under
concurrent multi-threaded access (e.g. in FastAPI / Uvicorn worker threads),
all PdfDocument operations must acquire this lock.
"""

from __future__ import annotations

import threading

PDFIUM_LOCK = threading.RLock()
