#!/usr/bin/env python3
"""Download required model weights for Surya and Marker document AI processors."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("download_models")


def download_models() -> None:
    logger.info("Checking and downloading Surya GGUF model weights...")
    try:
        from huggingface_hub import hf_hub_download
        from surya.settings import settings

        repo = settings.SURYA_GGUF_REPO  # "datalab-to/surya-ocr-2.5-gguf"
        model_file = settings.SURYA_GGUF_MODEL_FILE  # "surya-2.5.gguf"
        mmproj_file = settings.SURYA_GGUF_MMPROJ_FILE  # "surya-2.5-mmproj.gguf"

        logger.info(f"Downloading {model_file} from {repo}...")
        m_path = hf_hub_download(repo_id=repo, filename=model_file)
        logger.info(f"Downloaded model to: {m_path}")

        logger.info(f"Downloading {mmproj_file} from {repo}...")
        p_path = hf_hub_download(repo_id=repo, filename=mmproj_file)
        logger.info(f"Downloaded mmproj to: {p_path}")

        logger.info("Surya GGUF models ready!")
    except Exception as e:
        logger.error(f"Error downloading Surya GGUF models: {e}")
        sys.exit(1)


if __name__ == "__main__":
    download_models()
