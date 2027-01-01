#!/usr/bin/env python3
"""Daily lifetime traffic snapshot for GitHub views/clones and Hugging Face downloads.

GitHub's Traffic API retains only 14 days of views and clones, and Hugging Face
reports a rolling 30-day download counter. This script merges each day into
``metrics/traffic_history.json`` and renders ``metrics/TRAFFIC.md`` so history
is preserved indefinitely.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from src.rbi_pipeline.constants import (
    DISPLAY_NAME,
    GITHUB_REPO_SLUG,
    GITHUB_REPO_URL,
    HF_DATASET_REPO,
    HF_DATASET_URL,
)


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _http_get_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "india-rbi-traffic-snapshot/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def load_history(path: str) -> dict:
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            data.setdefault("github_daily_clones", {})
            data.setdefault("github_daily_views", {})
            data.setdefault("hf_snapshots", {})
            return data
    return {
        "schema_version": 1,
        "github_repo": GITHUB_REPO_SLUG,
        "hf_dataset": HF_DATASET_REPO,
        "github_daily_clones": {},
        "github_daily_views": {},
        "hf_snapshots": {},
        "last_github_status": "UNINITIALIZED",
        "last_hf_status": "UNINITIALIZED",
        "lifetime_totals": {},
        "updated_at_utc": _utcnow_iso(),
    }


def _merge_daily(bucket: dict, entries: list[dict]) -> None:
    for item in entries:
        ts = str(item.get("timestamp") or "")
        day = ts[:10]
        if len(day) != 10:
            continue
        cnt = int(item.get("count") or 0)
        uniq = int(item.get("uniques") or 0)
        prev = bucket.get(day)
        # Keep the highest recorded reading for a given UTC day (handles partial in-progress day).
        if prev is None or cnt > prev.get("count", 0) or uniq > prev.get("uniques", 0):
            bucket[day] = {"count": max(cnt, (prev or {}).get("count", 0)), "uniques": max(uniq, (prev or {}).get("uniques", 0))}


def recompute_totals(history: dict) -> dict:
    clones = history.get("github_daily_clones") or {}
    views = history.get("github_daily_views") or {}
    hf = history.get("hf_snapshots") or {}
    all_days = sorted(set(clones) | set(views) | set(hf))
    total_clones = sum(int(v.get("count") or 0) for v in clones.values())
    total_views = sum(int(v.get("count") or 0) for v in views.values())
    sum_uniq_clones = sum(int(v.get("uniques") or 0) for v in clones.values())
    sum_uniq_views = sum(int(v.get("uniques") or 0) for v in views.values())
    peak_hf = max((int(v.get("downloads_30d") or 0) for v in hf.values()), default=0)
    latest_hf_day = max(hf.keys()) if hf else None
    latest_hf = hf[latest_hf_day]["downloads_30d"] if latest_hf_day else 0
    history["lifetime_totals"] = {
        "total_clones": total_clones,
        "total_views": total_views,
        "sum_daily_unique_clones": sum_uniq_clones,
        "sum_daily_unique_views": sum_uniq_views,
        "github_days_recorded": len(set(clones) | set(views)),
        "hf_latest_downloads_30d": int(latest_hf),
        "hf_peak_downloads_30d": int(peak_hf),
        "hf_days_recorded": len(hf),
        "first_date": all_days[0] if all_days else None,
        "last_date": all_days[-1] if all_days else None,
    }
    history["updated_at_utc"] = _utcnow_iso()
    return history


def merge_traffic_data(
    history: dict,
    clones_payload: dict | None = None,
    views_payload: dict | None = None,
    hf_payload: dict | None = None,
    snapshot_day: str | None = None,
    github_status: str | None = None,
    hf_status: str | None = None,
) -> dict:
    if clones_payload and isinstance(clones_payload.get("clones"), list):
        _merge_daily(history["github_daily_clones"], clones_payload["clones"])
    if views_payload and isinstance(views_payload.get("views"), list):
        _merge_daily(history["github_daily_views"], views_payload["views"])
    if hf_payload:
        day = snapshot_day or _today_utc()
        sibs = hf_payload.get("siblings") or []
        pdf_count = int(hf_payload.get("pdf_count") or sum(1 for s in sibs if str(s.get("rfilename", "")).lower().endswith(".pdf")))
        history["hf_snapshots"][day] = {
            "downloads_30d": int(hf_payload.get("downloads") or 0),
            "likes": int(hf_payload.get("likes") or 0),
            "pdf_count": pdf_count,
            "gated": str(hf_payload.get("gated") or "false"),
            "last_modified": str(hf_payload.get("lastModified") or ""),
        }
    if github_status:
        history["last_github_status"] = github_status
    if hf_status:
        history["last_hf_status"] = hf_status
    return recompute_totals(history)


def render_traffic_md(history: dict) -> str:
    t = history.get("lifetime_totals") or {}
    clones = history.get("github_daily_clones") or {}
    views = history.get("github_daily_views") or {}
    hf = history.get("hf_snapshots") or {}
    all_gh_days = sorted(set(clones) | set(views), reverse=True)

    lines = [
        f"# {DISPLAY_NAME}: Lifetime Traffic Ledger",
        "",
        "GitHub retains repository traffic for 14 days and Hugging Face reports a rolling 30-day download counter. Daily snapshots are persisted in `metrics/traffic_history.json` so counts remain available across years.",
        "",
        f"- **GitHub Repository:** [{GITHUB_REPO_SLUG}]({GITHUB_REPO_URL})",
        f"- **Hugging Face Dataset:** [{HF_DATASET_REPO}]({HF_DATASET_URL})",
        f"- **Tracking Window:** {t.get('first_date') or 'N/A'} to {t.get('last_date') or 'N/A'}",
        f"- **Updated (UTC):** {history.get('updated_at_utc')}",
        f"- **Last GitHub API Status:** `{history.get('last_github_status')}`",
        f"- **Last Hugging Face API Status:** `{history.get('last_hf_status')}`",
        "",
        "## Lifetime totals",
        "",
        "| Metric | Value | Notes |",
        "| --- | ---: | --- |",
        f"| Total GitHub clones | {t.get('total_clones', 0):,} | Exact sum of daily clone counts across {t.get('github_days_recorded', 0)} recorded day(s) |",
        f"| Sum of daily unique cloners | {t.get('sum_daily_unique_clones', 0):,} | GitHub returns daily uniques only (cross-day overlap cannot be deduplicated) |",
        f"| Total GitHub views | {t.get('total_views', 0):,} | Exact sum of daily view counts across {t.get('github_days_recorded', 0)} recorded day(s) |",
        f"| Sum of daily unique viewers | {t.get('sum_daily_unique_views', 0):,} | GitHub returns daily uniques only (cross-day overlap cannot be deduplicated) |",
        f"| Latest Hugging Face downloads (30d rolling) | {t.get('hf_latest_downloads_30d', 0):,} | Rolling 30-day counter returned by the HF Hub API |",
        f"| Peak Hugging Face downloads (30d rolling) | {t.get('hf_peak_downloads_30d', 0):,} | Highest 30-day rolling reading recorded across {t.get('hf_days_recorded', 0)} snapshot(s) |",
        "",
        "## Recent daily GitHub traffic",
        "",
        "| Date (UTC) | Clones | Unique cloners | Views | Unique viewers |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for day in all_gh_days[:60]:
        c = clones.get(day) or {"count": 0, "uniques": 0}
        v = views.get(day) or {"count": 0, "uniques": 0}
        lines.append(f"| {day} | {c['count']:,} | {c['uniques']:,} | {v['count']:,} | {v['uniques']:,} |")

    if hf:
        lines.extend([
            "",
            "## Hugging Face snapshots",
            "",
            "| Date (UTC) | Downloads (30d) | Likes | PDFs | Gated |",
            "| --- | ---: | ---: | ---: | --- |",
        ])
        for day in sorted(hf.keys(), reverse=True)[:30]:
            s = hf[day]
            lines.append(f"| {day} | {s['downloads_30d']:,} | {s['likes']:,} | {s['pdf_count']:,} | {s['gated']} |")
    lines.append("")
    return "\n".join(lines)


def write_outputs(history: dict, history_path: str, md_path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(history_path)), exist_ok=True)
    tmp_json = history_path + ".tmp"
    with open(tmp_json, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(history, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp_json, history_path)

    os.makedirs(os.path.dirname(os.path.abspath(md_path)), exist_ok=True)
    tmp_md = md_path + ".tmp"
    with open(tmp_md, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_traffic_md(history))
    os.replace(tmp_md, md_path)


def fetch_and_update(history_path: str, md_path: str, gh_token: str | None = None, seed_json: str | None = None) -> int:
    history = load_history(history_path)
    if seed_json:
        with open(seed_json, encoding="utf-8") as fh:
            seed = json.load(fh)
        merge_traffic_data(
            history,
            clones_payload=seed.get("clones"),
            views_payload=seed.get("views"),
            hf_payload=seed.get("hf"),
            snapshot_day=seed.get("snapshot_day"),
            github_status="OK_SEEDED",
            hf_status="OK_SEEDED",
        )
        write_outputs(history, history_path, md_path)
        print(f"Seeded traffic ledger from {seed_json} -> {history_path}")
        return 0

    gh_status = "SKIPPED_NO_TOKEN"
    clones_payload = None
    views_payload = None
    token = gh_token or os.environ.get("ANALYTICS_PAT") or os.environ.get("GH_PAT")
    if token:
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "india-rbi-traffic-snapshot/1.0",
        }
        try:
            _, clones_payload = _http_get_json(f"https://api.github.com/repos/{GITHUB_REPO_SLUG}/traffic/clones", headers)
            _, views_payload = _http_get_json(f"https://api.github.com/repos/{GITHUB_REPO_SLUG}/traffic/views", headers)
            gh_status = "OK"
        except urllib.error.HTTPError as exc:
            if exc.code == 403:
                gh_status = "FORBIDDEN_NEEDS_ADMIN_READ"
                print("::warning::GitHub Traffic API returned HTTP 403. Configure ANALYTICS_PAT with Administration: read to capture views and clones.")
            else:
                gh_status = f"HTTP_{exc.code}"
                print(f"::warning::GitHub Traffic API returned HTTP {exc.code}: {exc.reason}")
        except Exception as exc:
            gh_status = f"ERROR:{type(exc).__name__}"
            print(f"::warning::GitHub Traffic API error: {exc}")

    hf_payload = None
    hf_status = "UNKNOWN"
    for candidate_slug in (HF_DATASET_REPO, "imsovikde/rbi-regulatory-archive-1991-2026"):
        try:
            _, data = _http_get_json(f"https://huggingface.co/api/datasets/{candidate_slug}")
            hf_payload = data
            hf_status = "OK" if candidate_slug == HF_DATASET_REPO else "OK_VIA_OLD_SLUG"
            break
        except urllib.error.HTTPError as exc:
            hf_status = f"HTTP_{exc.code}"
        except Exception as exc:
            hf_status = f"ERROR:{type(exc).__name__}"

    merge_traffic_data(
        history,
        clones_payload=clones_payload,
        views_payload=views_payload,
        hf_payload=hf_payload,
        github_status=gh_status,
        hf_status=hf_status,
    )
    write_outputs(history, history_path, md_path)
    print(f"Traffic snapshot complete: github={gh_status}, hf={hf_status}, totals={history['lifetime_totals']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", default=os.path.join(REPO_ROOT, "metrics", "traffic_history.json"))
    parser.add_argument("--md", default=os.path.join(REPO_ROOT, "metrics", "TRAFFIC.md"))
    parser.add_argument("--seed-from-json", default=None)
    args = parser.parse_args(argv)
    return fetch_and_update(args.history, args.md, seed_json=args.seed_from_json)


if __name__ == "__main__":
    raise SystemExit(main())
