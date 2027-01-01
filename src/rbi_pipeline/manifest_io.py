"""Dual single-file / yearly-shard I/O for archive ledger and inventory.

When passed a directory (for example ``manifest/ledger`` or
``manifest/inventory``), rows are read across sorted ``<YYYY>.csv`` or
``<YYYY>.jsonl`` shards and routed to per-year shards on write. When passed a
file path (for example in unit tests or ad-hoc CLI runs), the single file is
read or written directly.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
from collections import defaultdict
from datetime import datetime, timezone

LEDGER_FIELDS = [
    "file_path", "md_path", "category", "year", "listing_date",
    "headline", "document_id", "pdf_url", "hf_url", "pdf_sha256",
    "md_sha256", "status", "verification_status", "engine", "total_pages",
    "native_pages", "ocr_pages", "source", "converted_at_utc", "error",
]


def _is_shard_dir(path: str, ext: str) -> bool:
    if not path:
        return True
    if os.path.isdir(path):
        return True
    return not path.lower().endswith(ext)


def _extract_year(row: dict) -> str:
    raw = str(row.get("year") or "").strip()
    if len(raw) == 4 and raw.isdigit():
        return raw
    fp = str(row.get("file_path") or "").strip()
    parts = fp.split("/")
    if len(parts) >= 2 and len(parts[1]) == 4 and parts[1].isdigit():
        return parts[1]
    return "unknown"


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sorted_shard_files(directory: str, ext: str) -> list[str]:
    if not os.path.isdir(directory):
        return []
    names = sorted(n for n in os.listdir(directory) if n.lower().endswith(ext))
    return [os.path.join(directory, n) for n in names]


def manifest_exists(path: str) -> bool:
    return bool(path) and (os.path.isfile(path) or os.path.isdir(path))


def iter_ledger_rows(path: str):
    if not path:
        return
    if _is_shard_dir(path, ".csv"):
        for shard in _sorted_shard_files(path, ".csv"):
            with open(shard, newline="", encoding="utf-8") as fh:
                yield from csv.DictReader(fh)
    elif os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as fh:
            yield from csv.DictReader(fh)


def read_ledger_rows(path: str) -> list[dict]:
    return list(iter_ledger_rows(path))


def write_ledger_rows(path: str, rows: list[dict]) -> list[str]:
    """Atomically write all ledger rows to a single CSV or yearly shards."""
    if _is_shard_dir(path, ".csv"):
        os.makedirs(path, exist_ok=True)
        grouped: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            grouped[_extract_year(row)].append(row)
        written = []
        for year in sorted(grouped):
            shard_path = os.path.join(path, f"{year}.csv")
            tmp_path = shard_path + ".tmp"
            with open(tmp_path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=LEDGER_FIELDS, lineterminator="\n")
                writer.writeheader()
                for row in grouped[year]:
                    writer.writerow({k: row.get(k, "") for k in LEDGER_FIELDS})
            os.replace(tmp_path, shard_path)
            written.append(shard_path)
        return written
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=LEDGER_FIELDS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in LEDGER_FIELDS})
    os.replace(tmp_path, path)
    return [path]


def append_ledger_rows(path: str, rows: list[dict]) -> None:
    if not rows:
        return
    if _is_shard_dir(path, ".csv"):
        os.makedirs(path, exist_ok=True)
        grouped: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            grouped[_extract_year(row)].append(row)
        for year in sorted(grouped):
            shard_path = os.path.join(path, f"{year}.csv")
            need_header = not os.path.exists(shard_path) or os.path.getsize(shard_path) == 0
            with open(shard_path, "a", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=LEDGER_FIELDS, lineterminator="\n")
                if need_header:
                    writer.writeheader()
                for row in grouped[year]:
                    writer.writerow({k: row.get(k, "") for k in LEDGER_FIELDS})
        return
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    need_header = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=LEDGER_FIELDS, lineterminator="\n")
        if need_header:
            writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in LEDGER_FIELDS})


def iter_inventory_rows(path: str):
    if not path:
        return
    files = _sorted_shard_files(path, ".jsonl") if _is_shard_dir(path, ".jsonl") else ([path] if os.path.exists(path) else [])
    for fn in files:
        with open(fn, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue


def read_inventory_rows(path: str) -> list[dict]:
    return list(iter_inventory_rows(path))


def write_inventory_rows(path: str, rows: list[dict]) -> list[str]:
    if _is_shard_dir(path, ".jsonl"):
        os.makedirs(path, exist_ok=True)
        grouped: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            grouped[_extract_year(row)].append(row)
        written = []
        for year in sorted(grouped):
            shard_path = os.path.join(path, f"{year}.jsonl")
            tmp_path = shard_path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
                for row in grouped[year]:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            os.replace(tmp_path, shard_path)
            written.append(shard_path)
        return written
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.replace(tmp_path, path)
    return [path]


def append_inventory_rows(path: str, rows: list[dict]) -> None:
    if not rows:
        return
    if _is_shard_dir(path, ".jsonl"):
        os.makedirs(path, exist_ok=True)
        grouped: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            grouped[_extract_year(row)].append(row)
        for year in sorted(grouped):
            shard_path = os.path.join(path, f"{year}.jsonl")
            with open(shard_path, "a", encoding="utf-8", newline="\n") as fh:
                for row in grouped[year]:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        return
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _row_digest_ledger(rows: list[dict]) -> str:
    keys = sorted(
        json.dumps({k: str(r.get(k, "") or "") for k in LEDGER_FIELDS}, sort_keys=True, ensure_ascii=False)
        for r in rows
    )
    h = hashlib.sha256()
    for item in keys:
        h.update(item.encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def _row_digest_inventory(rows: list[dict]) -> str:
    keys = sorted(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in rows)
    h = hashlib.sha256()
    for item in keys:
        h.update(item.encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def _describe_shard_dir(repo_root: str, rel_dir: str, ext: str, is_csv: bool) -> dict:
    abs_dir = os.path.join(repo_root, rel_dir)
    shards = []
    total_rows = 0
    total_bytes = 0
    for fn in _sorted_shard_files(abs_dir, ext):
        year = os.path.splitext(os.path.basename(fn))[0]
        sz = os.path.getsize(fn)
        if is_csv:
            with open(fn, newline="", encoding="utf-8") as fh:
                row_count = sum(1 for _ in csv.DictReader(fh))
        else:
            with open(fn, encoding="utf-8") as fh:
                row_count = sum(1 for ln in fh if ln.strip())
        total_rows += row_count
        total_bytes += sz
        shards.append({
            "year": year,
            "path": os.path.relpath(fn, repo_root).replace("\\", "/"),
            "rows": row_count,
            "bytes": sz,
            "sha256": _sha256_file(fn),
        })
    return {
        "directory": rel_dir.replace("\\", "/"),
        "shard_count": len(shards),
        "total_rows": total_rows,
        "total_bytes": total_bytes,
        "shards": shards,
    }


def write_shard_index(repo_root: str) -> str:
    """Write deterministic manifest/SHARD_INDEX.json covering ledger, inventory, and catalog."""
    payload = {
        "schema_version": 1,
        "updated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ledger": _describe_shard_dir(repo_root, "manifest/ledger", ".csv", is_csv=True),
        "inventory": _describe_shard_dir(repo_root, "manifest/inventory", ".jsonl", is_csv=False),
        "catalog": _describe_shard_dir(repo_root, "manifest/catalog", ".jsonl", is_csv=False),
    }
    out_path = os.path.join(repo_root, "manifest", "SHARD_INDEX.json")
    tmp_path = out_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")
    os.replace(tmp_path, out_path)
    return out_path


def verify_migration(old_ledger_csv: str, ledger_dir: str, old_inventory_jsonl: str, inventory_dir: str) -> dict:
    """Assert exact row-count and order-independent SHA-256 parity across migration."""
    old_led = read_ledger_rows(old_ledger_csv)
    new_led = read_ledger_rows(ledger_dir)
    old_inv = read_inventory_rows(old_inventory_jsonl)
    new_inv = read_inventory_rows(inventory_dir)

    old_led_sha = _row_digest_ledger(old_led)
    new_led_sha = _row_digest_ledger(new_led)
    old_inv_sha = _row_digest_inventory(old_inv)
    new_inv_sha = _row_digest_inventory(new_inv)

    if len(old_led) != len(new_led) or old_led_sha != new_led_sha:
        raise ValueError(
            f"Ledger migration mismatch: rows {len(old_led)} vs {len(new_led)}, "
            f"sha {old_led_sha} vs {new_led_sha}"
        )
    if len(old_inv) != len(new_inv) or old_inv_sha != new_inv_sha:
        raise ValueError(
            f"Inventory migration mismatch: rows {len(old_inv)} vs {len(new_inv)}, "
            f"sha {old_inv_sha} vs {new_inv_sha}"
        )
    return {
        "ledger_rows": len(new_led),
        "ledger_sha256": new_led_sha,
        "inventory_rows": len(new_inv),
        "inventory_sha256": new_inv_sha,
    }
