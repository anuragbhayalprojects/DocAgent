"""FastAPI Entrypoint for DocAgent Document Intelligence Application."""

from __future__ import annotations

import uvicorn

from docagent.api.routes import create_app

app = create_app()

if __name__ == "__main__":
    uvicorn.run("docagent.api.main:app", host="127.0.0.1", port=8000, reload=True)
