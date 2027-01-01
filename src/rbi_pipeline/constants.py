"""Canonical identifiers and endpoints for the India RBI Regulatory Archive."""

from __future__ import annotations

from datetime import datetime, timezone

GITHUB_OWNER = "imsovikde"
REPO_NAME = "india-rbi-regulatory-archive"
GITHUB_REPO_SLUG = f"{GITHUB_OWNER}/{REPO_NAME}"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_REPO_SLUG}"
GITHUB_RAW_BASE_URL = f"https://raw.githubusercontent.com/{GITHUB_REPO_SLUG}/main"
HF_DATASET_REPO = GITHUB_REPO_SLUG
HF_DATASET_URL = f"https://huggingface.co/datasets/{HF_DATASET_REPO}"
PORTAL_URL = "https://rbi-archive.pages.dev"
MCP_ENDPOINT_URL = f"{PORTAL_URL}/mcp"
DISPLAY_NAME = "India RBI Regulatory Archive"
ARCHIVE_START_YEAR = 1991
INVENTORY_START_YEAR = 1992


def current_utc_year() -> int:
    return datetime.now(timezone.utc).year
