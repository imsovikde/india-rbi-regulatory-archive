#!/usr/bin/env python3
"""Dynamic metadata and counter synchronization engine.

Calculates live document counts, category breakdowns, year spans, and
generates SEO/AEO metadata artifacts without hardcoded static counts.
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone

from .constants import (
    DISPLAY_NAME,
    GITHUB_RAW_BASE_URL,
    GITHUB_REPO_SLUG,
    GITHUB_REPO_URL,
    HF_DATASET_URL,
    PORTAL_URL,
    current_utc_year,
)
from .manifest_io import iter_inventory_rows, iter_ledger_rows, manifest_exists

HF_FOLDERS = [
    "Master-Directions",
    "Notifications",
    "Master-Circulars",
    "Draft-Notifications-Guidelines",
    "Circulars",
    "Press-Releases",
]

DEFAULT_BLOCKED_COUNT = 3864


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_inventory_path(repo_root: str) -> str:
    candidates = [
        os.path.join(repo_root, "manifest", "inventory"),
        os.path.join(repo_root, "manifest", "hf_inventory.jsonl"),
        os.path.join(repo_root, "manifest", "hf_88236_inventory.jsonl"),
    ]
    for p in candidates:
        if manifest_exists(p):
            return p
    return candidates[0]


def resolve_ledger_path(repo_root: str) -> str:
    candidates = [
        os.path.join(repo_root, "manifest", "ledger"),
        os.path.join(repo_root, "manifest", "sha256_conversion_ledger.csv"),
    ]
    for p in candidates:
        if manifest_exists(p):
            return p
    return candidates[0]


def get_archive_metrics(repo_root: str) -> dict:
    """Read inventory, ledger, and URL manifests to compute live counts."""
    inventory_path = resolve_inventory_path(repo_root)
    ledger_path = resolve_ledger_path(repo_root)
    urls_path = os.path.join(repo_root, "manifest", "pdf_final_direct_urls.txt")

    inventory_count = 0
    by_folder = Counter()
    by_year = Counter()
    years = set()

    if manifest_exists(inventory_path):
        for row in iter_inventory_rows(inventory_path):
            inventory_count += 1
            folder = row.get("category") or (row.get("file_path", "").split("/")[0] if "/" in row.get("file_path", "") else "Unknown")
            by_folder[folder] += 1
            try:
                y = int(row.get("year", 0))
                if y > 0:
                    by_year[y] += 1
                    years.add(y)
            except Exception:
                pass

    done_count = 0
    by_folder_done = Counter()
    by_year_done = Counter()

    if manifest_exists(ledger_path):
        for row in iter_ledger_rows(ledger_path):
            if (row.get("status") or "").strip() == "DONE":
                done_count += 1
                folder = row.get("category") or (row.get("file_path", "").split("/")[0] if "/" in row.get("file_path", "") else "Unknown")
                by_folder_done[folder] += 1
                try:
                    y = int(row.get("year", 0))
                    if y > 0:
                        by_year_done[y] += 1
                        years.add(y)
                except Exception:
                    pass

    direct_urls_count = 0
    if os.path.exists(urls_path):
        with open(urls_path, "r", encoding="utf-8") as f:
            direct_urls_count = sum(1 for line in f if line.strip())

    year_min = min(years) if years else 1992
    year_max = max(years) if years else current_utc_year()
    total_count = inventory_count if inventory_count > 0 else done_count
    remaining_count = max(0, total_count - done_count)
    pct = (done_count / total_count * 100.0) if total_count else 100.0

    return {
        "total_pdfs": total_count,
        "total_done": done_count,
        "total_remaining": remaining_count,
        "pct": pct,
        "year_min": year_min,
        "year_max": year_max,
        "direct_urls_count": direct_urls_count,
        "blocked_count": DEFAULT_BLOCKED_COUNT,
        "census_total": total_count + DEFAULT_BLOCKED_COUNT,
        "by_folder": dict(by_folder),
        "by_folder_done": dict(by_folder_done),
        "by_year": dict(by_year),
        "by_year_done": dict(by_year_done),
    }


def build_schema_org_jsonld(repo_root: str, metrics: dict | None = None) -> str:
    """Generate Schema.org Dataset JSON-LD manifest."""
    metrics = metrics or get_archive_metrics(repo_root)
    seo_dir = os.path.join(repo_root, "seo")
    os.makedirs(seo_dir, exist_ok=True)
    out_path = os.path.join(seo_dir, "schema_org_dataset.jsonld")

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    dataset_jsonld = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "@id": f"{GITHUB_REPO_URL}#dataset",
        "identifier": GITHUB_REPO_URL,
        "name": DISPLAY_NAME,
        "alternateName": [
            "RBI Regulatory Archive",
            "RBI Regulatory Markdown Archive",
            "Reserve Bank of India Regulatory Archive",
        ],
        "description": (
            f"Agent-first Markdown archive of {metrics['total_done']:,} inventoried Reserve Bank of India regulatory PDFs "
            f"({metrics['year_min']}-{metrics['year_max']}) with SHA-256 verification, statutory graph indexes, llms.txt, and MCP API."
        ),
        "url": GITHUB_REPO_URL,
        "sameAs": [
            HF_DATASET_URL,
            f"{PORTAL_URL}/",
            f"{GITHUB_REPO_URL}/wiki",
            "https://www.npmjs.com/package/rbi-doc-mcp",
            "https://gist.github.com/imsovikde/02ddfa13fc1e20d2701d909b35893398",
            "https://gist.github.com/imsovikde/941086d5423be658a98407aa6a526732",
        ],
        "isBasedOn": "https://www.rbi.org.in/",
        "license": "https://www.apache.org/licenses/LICENSE-2.0",
        "isAccessibleForFree": True,
        "dateModified": today,
        "measurementTechnique": (
            "5-stage deterministic PDF-to-Markdown conversion (Ghostscript repair, PyMuPDF inspection, "
            "Firecrawl AnyDoc native extraction, RapidOCR and Tesseract OCR fallback, and SHA-256 verification)."
        ),
        "citation": f"{GITHUB_REPO_URL}/blob/main/CITATION.cff",
        "keywords": [
            "Reserve Bank of India",
            "RBI circulars",
            "RBI Master Directions",
            "RBI Notifications",
            "Indian banking law",
            "FEMA",
            "KYC",
            "NBFC regulation",
            "Banking Regulation Act 1949",
            "llms.txt",
            "Model Context Protocol",
            "RAG dataset",
        ],
        "creator": {
            "@type": "Person",
            "@id": "https://github.com/imsovikde#person",
            "name": "Souvik Dey",
            "email": "imsovikde@gmail.com",
            "url": "https://github.com/imsovikde",
        },
        "publisher": {
            "@id": "https://github.com/imsovikde#person",
        },
        "temporalCoverage": f"{metrics['year_min']}-01-01/{metrics['year_max']}-12-31",
        "spatialCoverage": {"@type": "Place", "name": "India"},
        "inLanguage": ["en", "hi"],
        "variableMeasured": [
            {
                "@type": "PropertyValue",
                "name": "total_documents",
                "value": metrics["total_pdfs"],
            },
            {
                "@type": "PropertyValue",
                "name": "converted_documents",
                "value": metrics["total_done"],
            },
            {
                "@type": "PropertyValue",
                "name": "census_total",
                "value": metrics["census_total"],
            },
            {
                "@type": "PropertyValue",
                "name": "direct_rbi_urls",
                "value": metrics["direct_urls_count"],
            },
        ],
        "distribution": [
            {
                "@type": "DataDownload",
                "name": "Agent Entry Map (llms.txt)",
                "encodingFormat": "text/plain",
                "contentUrl": f"{GITHUB_RAW_BASE_URL}/llms.txt",
            },
            {
                "@type": "DataDownload",
                "name": "Master Repository Index (Markdown)",
                "encodingFormat": "text/markdown",
                "contentUrl": f"{GITHUB_RAW_BASE_URL}/INDEX.md",
            },
            {
                "@type": "DataDownload",
                "name": "Full Directory Map for LLMs (llms-full.txt)",
                "encodingFormat": "text/plain",
                "contentUrl": f"{GITHUB_RAW_BASE_URL}/llms-full.txt",
            },
            {
                "@type": "DataDownload",
                "name": "Sharded Manifest Index (SHARD_INDEX.json)",
                "encodingFormat": "application/json",
                "contentUrl": f"{GITHUB_RAW_BASE_URL}/manifest/SHARD_INDEX.json",
            },
            {
                "@type": "DataDownload",
                "name": "Circular Reference Map (circular_ref_to_path.json)",
                "encodingFormat": "application/json",
                "contentUrl": f"{GITHUB_RAW_BASE_URL}/index/agent_router/circular_ref_to_path.json",
            },
        ],
        "subjectOf": {
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": "How do I find a specific RBI circular by reference number?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "Look up the official circular reference (for example RBI/2024-25/123) in index/agent_router/circular_ref_to_path.json or call resolve_rbi_doc via https://rbi-archive.pages.dev/mcp or npx rbi-doc-mcp --resolve.",
                    },
                },
                {
                    "@type": "Question",
                    "name": "How can I check if an RBI circular is active, amended, or superseded?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "Inspect index/agent_router/citation_and_consequence_graph.jsonl for SUPERSEDES, AMENDS, and REPEALS edges, or query verify_circular_validity through the MCP endpoint or CLI.",
                    },
                },
                {
                    "@type": "Question",
                    "name": "How can I verify that a Markdown document matches the original RBI PDF?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "Each file under data/ stores pdf_sha256, md_sha256, source_rbi_url, and source_hf_url in YAML frontmatter, matching the yearly ledger shards listed in manifest/SHARD_INDEX.json.",
                    },
                },
            ],
        },
    }

    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(dataset_jsonld, f, indent=2)
        f.write("\n")

    return out_path


def build_sitemap_index(repo_root: str, metrics: dict | None = None) -> str:
    """Generate seo/sitemap_index.xml listing category and yearly indexes."""
    metrics = metrics or get_archive_metrics(repo_root)
    seo_dir = os.path.join(repo_root, "seo")
    os.makedirs(seo_dir, exist_ok=True)
    out_path = os.path.join(seo_dir, "sitemap_index.xml")

    base_url = f"{GITHUB_REPO_URL}/blob/main"
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    urls = [
        f"{base_url}/README.md",
        f"{base_url}/INDEX.md",
        f"{base_url}/ARCHITECTURE.md",
        f"{base_url}/CITATION.cff",
        f"{base_url}/mcp-guide.md",
        f"{base_url}/llms.txt",
        f"{base_url}/llms-full.txt",
        f"{base_url}/manifest/README.md",
        f"{base_url}/manifest/SHARD_INDEX.json",
        f"{base_url}/metrics/TRAFFIC.md",
        f"{base_url}/index/agent_router/TRIAGE_GUIDE.md",
        f"{base_url}/index/agent_router/AEO_REGULATORY_FAQ.md",
        f"{base_url}/index/agent_router/active_master_directions_by_entity.md",
        f"{base_url}/index/agent_router/circular_ref_to_path.json",
        f"{GITHUB_REPO_URL}/wiki",
    ]
    for cat in HF_FOLDERS:
        cat_feed = f"llms-{cat.lower().replace('-', '_')}.txt"
        if os.path.exists(os.path.join(repo_root, cat_feed)):
            urls.append(f"{base_url}/{cat_feed}")

    for cat in HF_FOLDERS:
        urls.append(f"{base_url}/index/by_category/{cat}.md")

    years = sorted(metrics.get("by_year", {}).keys())
    if os.path.exists(os.path.join(repo_root, "index", "by_year", "1991.md")) and 1991 not in years:
        years = [1991] + years
    for y in years:
        urls.append(f"{base_url}/index/by_year/{y}.md")

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for u in urls:
        lines.append("  <url>")
        lines.append(f"    <loc>{u}</loc>")
        lines.append(f"    <lastmod>{today}</lastmod>")
        lines.append("    <changefreq>weekly</changefreq>")
        lines.append("  </url>")
    lines.append("</urlset>")

    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    return out_path


def build_repo_metadata_payload(metrics: dict) -> dict:
    """Return canonical GitHub repository description, homepage, and 20 topics."""
    desc = (
        f"Agent-first Markdown archive of {metrics['total_done']:,}+ India RBI regulatory PDFs "
        f"({metrics['year_min']}-{metrics['year_max']}) with SHA-256 verification, statutory graph indexes, "
        f"llms.txt, and MCP API."
    )
    topics = [
        "rbi", "reserve-bank-of-india", "indian-law", "banking-regulation",
        "legal-tech", "regtech", "financial-regulation", "fema", "kyc", "nbfc",
        "markdown-archive", "llms-txt", "mcp", "model-context-protocol",
        "rag-dataset", "ai-agents", "python", "ocr", "pdf-to-markdown", "open-data",
    ]
    return {
        "description": desc,
        "homepage": "https://rbi-archive.pages.dev/",
        "topics": topics,
    }


def sync_github_repo_metadata(repo_root: str, metrics: dict | None = None) -> bool:
    """Update GitHub repository description, homepage, and topics using gh repo edit."""
    metrics = metrics or get_archive_metrics(repo_root)
    payload = build_repo_metadata_payload(metrics)
    cmd = [
        "gh", "repo", "edit", GITHUB_REPO_SLUG,
        "--description", payload["description"],
        "--homepage", payload["homepage"],
    ]
    for t in payload["topics"]:
        cmd.extend(["--add-topic", t])

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return res.returncode == 0
    except Exception as exc:
        print(f"warning: gh repo edit failed: {exc}", file=sys.stderr)
        return False


def main(argv: list[str] | None = None) -> int:
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    metrics = get_archive_metrics(repo_root)
    print(f"Live archive metrics: {metrics['total_done']}/{metrics['total_pdfs']} ({metrics['pct']:.4f}%)")

    jsonld_path = build_schema_org_jsonld(repo_root, metrics)
    print(f"Generated Schema.org JSON-LD: {jsonld_path}")

    sitemap_path = build_sitemap_index(repo_root, metrics)
    print(f"Generated Sitemap XML: {sitemap_path}")

    synced = sync_github_repo_metadata(repo_root, metrics)
    print(f"GitHub repository description synced: {synced}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
