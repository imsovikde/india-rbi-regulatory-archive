# Manifest Directory Guide

This directory stores machine-readable source-of-truth manifests for the India RBI Regulatory Archive, sharded by year so every file stays well below GitHub's 50 MiB warning threshold.

## Layout

- `SHARD_INDEX.json`: Single entry point listing every shard path, year, row count, byte size, and SHA-256 digest across `ledger/`, `inventory/`, and `catalog/`.
- `ledger/<YYYY>.csv`: Conversion verification ledger (`pdf_sha256`, `md_sha256`, page counts, engine, status), split by document year.
- `inventory/<YYYY>.jsonl`: Source PDF inventory synchronized with Hugging Face (`imsovikde/india-rbi-regulatory-archive`), split by document year.
- `catalog/<YYYY>.jsonl`: Compact agent metadata catalog, split by document year.
- `pdf_final_direct_urls.txt`: Deduplicated list of canonical direct RBI PDF URLs.
- `state_ef.bin`: Elias-Fano encoded completion bitset derived from `ledger/`.

## Agent Discovery

1. Read `manifest/SHARD_INDEX.json` first to inspect exact counts, years, and shard checksums.
2. Load only the specific `<YYYY>` shard you need instead of scanning all years.
3. In Python, use `src/rbi_pipeline/manifest_io.py` (`iter_ledger_rows`, `iter_inventory_rows`, `append_ledger_rows`, `append_inventory_rows`, `write_shard_index`).
