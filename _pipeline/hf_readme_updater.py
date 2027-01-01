#!/usr/bin/env python3
"""Hugging Face dataset card README.md synchronizer.

Generates and uploads the canonical dataset card to
https://huggingface.co/datasets/imsovikde/india-rbi-regulatory-archive
with SEO/GEO/AEO metadata, live document counts, category breakdowns,
clickable hyperlinks, provenance details, and BibTeX citation.
"""

from __future__ import annotations

import argparse
import os
import sys

SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, SCRIPTS_DIR)

from src.rbi_pipeline.constants import (
    DISPLAY_NAME,
    GITHUB_RAW_BASE_URL,
    GITHUB_REPO_SLUG,
    GITHUB_REPO_URL,
    HF_DATASET_REPO,
    HF_DATASET_URL,
    MCP_ENDPOINT_URL,
    PORTAL_URL,
)
from src.rbi_pipeline.dynamic_meta import get_archive_metrics, HF_FOLDERS

DATASET_REPO = HF_DATASET_REPO


def build_hf_dataset_card_text(metrics: dict) -> str:
    total = metrics["total_pdfs"]
    done = metrics["total_done"]
    year_min = metrics["year_min"]
    year_max = metrics["year_max"]
    by_folder = metrics["by_folder"]
    by_folder_done = metrics["by_folder_done"]

    lines = [
        "---",
        "annotations_creators:",
        "- no-annotation",
        "language:",
        "- en",
        "- hi",
        "language_creators:",
        "- original-data",
        "license:",
        "- cc0-1.0",
        "multilinguality:",
        "- multilingual",
        "size_categories:",
        "- 10K<n<100K",
        "source_datasets:",
        "- original",
        "tags:",
        "- legal",
        "- rbi",
        "- reserve-bank-of-india",
        "- rbi-circulars",
        "- master-directions",
        "- indian-banking-law",
        "- finance",
        "- banking",
        "- regulatory",
        "- fema",
        "- kyc",
        "- nbfc",
        "- india",
        "- pdf",
        "- rag",
        "- mcp",
        "- llms-txt",
        "task_categories:",
        "- text-retrieval",
        "- question-answering",
        "task_ids:",
        "- document-retrieval",
        f"pretty_name: {DISPLAY_NAME}",
        "---",
        "",
        f"# {DISPLAY_NAME}",
        "",
        f"{DISPLAY_NAME} stores untouched source PDF binaries for publicly downloadable Reserve Bank of India (RBI) regulatory documents ({year_min} through {year_max}), paired 1:1 with a SHA-256-verified GitHub-Flavored Markdown mirror, statutory citation graph, `llms.txt` index, and Model Context Protocol (MCP) endpoints.",
        "",
        f"[GitHub Markdown Archive]({GITHUB_REPO_URL}) | [Web Portal]({PORTAL_URL}) | [MCP Endpoint]({MCP_ENDPOINT_URL}) | [Docs (llms.txt)]({GITHUB_RAW_BASE_URL}/llms.txt) | [Manifest Shards]({GITHUB_REPO_URL}/blob/main/manifest/SHARD_INDEX.json) | [Traffic Ledger]({GITHUB_REPO_URL}/blob/main/metrics/TRAFFIC.md) | [Wiki]({GITHUB_REPO_URL}/wiki)",
        "",
        "## What is in this dataset?",
        "",
        f"This Hugging Face repository is the binary source of truth for {total:,} Reserve Bank of India PDFs across six official categories: Master Directions, Master Circulars, Notifications, Draft Notifications and Guidelines, Circulars, and Press Releases. Automated sync workflows check official `rbi.org.in` and `rbidocs.rbi.org.in` endpoints twice a week and backfill newly published PDFs here.",
        "",
        "## Live document census",
        "",
        f"- **Total PDF Documents:** {total:,}",
        f"- **Converted to Markdown:** {done:,}",
        f"- **Conversion Status:** {metrics['pct']:.4f}% complete",
        f"- **Temporal Span:** {year_min} through {year_max}",
        "",
        "| Category | Total PDFs | Converted to Markdown | Coverage |",
        "| --- | ---: | ---: | ---: |",
    ]

    for cat in HF_FOLDERS:
        tot = by_folder.get(cat, 0)
        c_done = by_folder_done.get(cat, 0)
        pct = (c_done / tot * 100.0) if tot else 100.0
        lines.append(f"| {cat} | {tot:,} | {c_done:,} | {pct:.4f}% |")

    lines.extend([
        "",
        "## Where are the converted Markdown files and indexes?",
        "",
        f"Every PDF in this dataset maps 1:1 to a Markdown document at `data/<Category>/<YYYY>/<exact PDF stem>.md` in [{GITHUB_REPO_SLUG}]({GITHUB_REPO_URL}). File stems are never renamed or truncated.",
        "",
        f"- [Master Table of Contents (INDEX.md)]({GITHUB_REPO_URL}/blob/main/INDEX.md)",
        f"- [Agent Entry Point (llms.txt)]({GITHUB_RAW_BASE_URL}/llms.txt) and [Full Directory (llms-full.txt)]({GITHUB_RAW_BASE_URL}/llms-full.txt)",
        f"- [Statutory Hierarchy Triage Guide]({GITHUB_REPO_URL}/blob/main/index/agent_router/TRIAGE_GUIDE.md)",
        f"- [AEO Regulatory FAQ]({GITHUB_REPO_URL}/blob/main/index/agent_router/AEO_REGULATORY_FAQ.md)",
        f"- [Circular Reference Lookup Map]({GITHUB_REPO_URL}/blob/main/index/agent_router/circular_ref_to_path.json)",
        f"- [Sharded Ledger and Inventory Index]({GITHUB_REPO_URL}/blob/main/manifest/SHARD_INDEX.json)",
        f"- [Hosted Search Portal]({PORTAL_URL}) and [Streamable HTTP MCP Endpoint]({MCP_ENDPOINT_URL})",
        "- Offline CLI and local stdio MCP server: [rbi-doc-mcp on npm](https://www.npmjs.com/package/rbi-doc-mcp) (`npx rbi-doc-mcp --local`)",
        f"- Companion helper Gists: [Python URL-shard resolver](https://gist.github.com/imsovikde/02ddfa13fc1e20d2701d909b35893398) and [MCP client JSON configs](https://gist.github.com/imsovikde/941086d5423be658a98407aa6a526732)",
        "",
        "## How is the dataset organized?",
        "",
        "PDFs are stored in category and year folders matching the GitHub Markdown repository:",
        "",
        "```text",
        "<Category>/<YYYY>/YYYY-MM-DD_<Category>_<Document-ID>_<Headline>.pdf",
        "```",
        "",
        "## Frequently asked questions",
        "",
        "### How do I find a specific RBI circular by reference number?",
        "",
        f"Look up the official circular reference (such as `RBI/2024-25/123`) in [circular_ref_to_path.json]({GITHUB_REPO_URL}/blob/main/index/agent_router/circular_ref_to_path.json) or query the hosted MCP endpoint at [{MCP_ENDPOINT_URL}]({MCP_ENDPOINT_URL}). Each entry resolves to the verified Markdown file and its matching source PDF path.",
        "",
        "### How can I verify document integrity against the original PDF?",
        "",
        f"Each Markdown document records `pdf_sha256` and `md_sha256` inside its YAML frontmatter, matching the yearly ledger shards listed in [manifest/SHARD_INDEX.json]({GITHUB_REPO_URL}/blob/main/manifest/SHARD_INDEX.json). Automated GitHub Actions audits verify parity across 12 gates.",
        "",
        "### Are automated redirects active from the previous slug?",
        "",
        f"Yes. Previous references to `imsovikde/rbi-regulatory-archive-1991-2026` redirect automatically on both Hugging Face (`HTTP 307`) and GitHub (`HTTP 301`) to [{HF_DATASET_REPO}]({HF_DATASET_URL}) and [{GITHUB_REPO_URL}]({GITHUB_REPO_URL}).",
        "",
        "## Provenance and maintenance",
        "",
        "Maintained by [Souvik Dey](https://github.com/imsovikde) (`imsovikde@gmail.com`). Automated pipeline commits on GitHub are signed with RSA-4096 GPG key `E3A0ABB6FBEC5840` (fingerprint `6AD3CFAE64F0C29C79EB4094E3A0ABB6FBEC5840`). This independent archive mirrors public Reserve Bank of India publications over which no copyright is claimed, and is not affiliated with or endorsed by the Reserve Bank of India. Pipeline code and index schemas are licensed under Apache-2.0.",
        "",
        "## Citation",
        "",
        f"Machine-readable citation metadata is available in [CITATION.cff]({GITHUB_REPO_URL}/blob/main/CITATION.cff).",
        "",
        "```bibtex",
        "@dataset{dey_india_rbi_regulatory_archive,",
        "  author = {Dey, Souvik},",
        f"  title = {{{DISPLAY_NAME}}},",
        f"  year = {{{year_max}}},",
        f"  url = {{{HF_DATASET_URL}}},",
        f"  note = {{Paired Markdown archive and statutory index: {GITHUB_REPO_URL}}}",
        "}",
        "```",
    ])

    return "\n".join(lines) + "\n"


def sync_hf_card(repo_root: str, token: str | None = None, dry_run: bool = False) -> bool:
    token = token or os.environ.get("HF_TOKEN")
    metrics = get_archive_metrics(repo_root)
    card_text = build_hf_dataset_card_text(metrics)

    if dry_run or not token:
        print(f"Hugging Face Card sync (dry-run={dry_run}, token_set={bool(token)}):")
        print(f"Generated card text for {metrics['total_pdfs']} PDFs ({metrics['year_min']}-{metrics['year_max']})")
        return True

    try:
        from huggingface_hub import HfApi
        api = HfApi(token=token)
        api.upload_file(
            path_or_fileobj=card_text.encode("utf-8"),
            path_in_repo="README.md",
            repo_id=DATASET_REPO,
            repo_type="dataset",
            commit_message=f"chore: update dataset card ({DISPLAY_NAME}) | {metrics['total_done']}/{metrics['total_pdfs']} PDFs",
        )
        print(f"Hugging Face dataset card README.md uploaded successfully to {DATASET_REPO}.")
        return True
    except Exception as exc:
        print(f"warning: HfApi upload failed ({exc}). Continuing fallback mode.", file=sys.stderr)
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="build card text without uploading")
    args = parser.parse_args(argv)

    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    ok = sync_hf_card(repo_root, dry_run=args.dry_run)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
