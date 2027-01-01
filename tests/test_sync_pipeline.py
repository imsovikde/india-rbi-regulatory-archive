"""Unit tests for the RBI archive sync, audit, and intelligent commit pipeline."""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
import urllib.parse
from unittest import mock

from src.rbi_pipeline import constants, dynamic_meta, human_style_linter, indexer, manifest_io, metadata_sync, rbi_crawler, seo_aeo_engine
from src.rbi_pipeline.math_kernel import mphf_arena
from scripts import audit_parity, generate_sync_commit_message, register_new_documents, snapshot_traffic


PRESS_RELEASE_HTML = """
<html><body>
<table class="tablebg" width="100%">
  <tr><td class="tableheader" colspan="4"><b>Nov 20, 2026<b></td></tr>
  <tr>
    <td><a class='link2' href=BS_PressReleaseDisplay.aspx?prid=64017>Conversion/Switch of State Government Securities</a></td>
    <td><a href='https://rbidocs.rbi.org.in/rdocs/PressRelease/PDFs/PR153980EC0AE092E14AE6963872D7C9520E39.PDF'>PDF</a></td>
  </tr>
</table>
<footer>
  <a href="https://rbidocs.rbi.org.in/rdocs/content/pdfs/Accessibility20012026.pdf">Accessibility</a>
  <a href="https://rbidocs.rbi.org.in/rdocs/content/pdfs/Utkarsh202910042026.pdf">Utkarsh</a>
</footer>
</body></html>
"""

MASTER_CIRCULAR_HTML = """
<html><body>
<table class="tablebg">
  <tr><td class="tableheader"><b>Financial Inclusion and Development</b></td></tr>
  <tr><td class="tableheader"><b>Oct 01, 2026</b></td></tr>
  <tr>
    <td><a class='link2' href=BS_ViewMasCirculardetails.aspx?id=13716>Master Circular - Credit Facilities</a></td>
    <td><a href="http://rbidocs.rbi.org.in/rdocs/notification/PDFs/272MC011020266691348260DF4CF99ACE017F146409F1.PDF">PDF</a></td>
  </tr>
</table>
</body></html>
"""

CIRCULAR_INDEX_HTML = """
<html><body>
<table class="tablebg">
  <tr><th>Circular Number</th><th>Date Of Issue</th><th>Department</th><th>Subject</th><th>Meant For</th></tr>
  <tr>
    <td><a class="link2" href="BS_CircularIndexDisplay.aspx?Id=13749">RBI/2026-2027/303<BR>DoR.AML.REC.255/14.06.001/2026-27</a></td>
    <td>30.10.2026</td>
    <td>Department of Regulation</td>
    <td>Implementation of Section 51A of UAPA, 1967</td>
    <td>Commercial Banks</td>
  </tr>
  <tr>
    <td><a class="link2" href="BS_CircularIndexDisplay.aspx?Id=99999">RBI/2026-2027/399</a></td>
    <td>21.11.2026</td>
    <td>Department of Regulation</td>
    <td>New Circular Subject Example</td>
    <td>Commercial Banks</td>
  </tr>
</table>
</body></html>
"""

CIRCULAR_DETAIL_HTML = """
<html><body>
<table class="tablebg">
  <tr><td class="tableheader">
    <a href="https://rbidocs.rbi.org.in/rdocs/Notification/PDFs/NEWCIRC99999.PDF">PDF</a>
  </td></tr>
</table>
<a href="https://rbidocs.rbi.org.in/rdocs/content/pdfs/Accessibility20012026.pdf">Accessibility</a>
</body></html>
"""


class TestSyncPipeline(unittest.TestCase):
    def test_press_release_table_excludes_footer_and_extracts_meta(self):
        fake_resp = mock.Mock(status_code=200, text=PRESS_RELEASE_HTML, headers={})
        with mock.patch.object(rbi_crawler, "_http_get", return_value=fake_resp):
            records, tel = rbi_crawler.crawl_index_records(
                "Press-Releases",
                rbi_crawler.RBI_INDEX_ENDPOINTS["Press-Releases"],
            )
        self.assertEqual(tel["status"], "OK")
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["category"], "Press-Releases")
        self.assertEqual(rec["document_id"], "64017")
        self.assertEqual(rec["listing_date"], "Nov 20, 2026")
        self.assertEqual(rec["iso_date"], "2026-11-20")
        self.assertEqual(rec["headline"], "Conversion/Switch of State Government Securities")
        self.assertTrue(rec["pdf_url"].endswith("PR153980EC0AE092E14AE6963872D7C9520E39.PDF"))

    def test_http_scheme_deduplication(self):
        known_norm = {
            rbi_crawler.normalize_url(
                "https://rbidocs.rbi.org.in/rdocs/notification/PDFs/272MC011020266691348260DF4CF99ACE017F146409F1.PDF"
            )
        }
        fake_resp = mock.Mock(status_code=200, text=MASTER_CIRCULAR_HTML, headers={})
        with mock.patch.object(rbi_crawler, "_http_get", return_value=fake_resp):
            records, tel = rbi_crawler.crawl_index_records(
                "Master-Circulars",
                rbi_crawler.RBI_INDEX_ENDPOINTS["Master-Circulars"],
                known_norm=known_norm,
            )
        self.assertEqual(tel["total_found"], 1)
        self.assertEqual(tel["new_count"], 0)
        self.assertEqual(records, [])

    def test_circular_index_follows_only_unknown_detail_pages(self):
        def fake_get(url, timeout=60, retries=4):
            if "Id=99999" in url:
                return mock.Mock(status_code=200, text=CIRCULAR_DETAIL_HTML, headers={})
            return mock.Mock(status_code=200, text=CIRCULAR_INDEX_HTML, headers={})

        known_keys = {"bs_circularindexdisplay.aspx:id=13749"}
        with mock.patch.object(rbi_crawler, "_http_get", side_effect=fake_get):
            records, tel = rbi_crawler.crawl_index_records(
                "Circular-Index",
                rbi_crawler.RBI_INDEX_ENDPOINTS["Circular-Index"],
                known_listing_keys=known_keys,
            )
        self.assertEqual(tel["detail_fetches"], 1)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["category"], "Circulars")
        self.assertEqual(records[0]["listing_date"], "Nov 21, 2026")
        self.assertEqual(records[0]["headline"], "New Circular Subject Example")

    def test_canonical_name_uses_singular_prefix(self):
        info = rbi_crawler.derive_canonical_name(
            "https://rbidocs.rbi.org.in/rdocs/PressRelease/PDFs/PR153980EC0AE092E14AE6963872D7C9520E39.PDF",
            listing_url="https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=64017",
            headline="Conversion/Switch of State Government Securities",
            listing_date="Nov 20, 2026",
            category="Press-Releases",
            document_id="64017",
        )
        self.assertEqual(info["category"], "Press-Releases")
        self.assertEqual(
            info["file_name"],
            "2026-11-20_Press-Release_64017_Conversion-Switch of State Government Securities.pdf",
        )

    def test_gate_c_verifies_gpg_under_empty_gnupghome(self):
        if os.environ.get("GITHUB_EVENT_NAME") == "pull_request":
            self.skipTest("PR checkout HEAD is GitHub's synthetic merge commit signed by web-flow")
        with tempfile.TemporaryDirectory() as empty_gnupg:
            old = os.environ.get("GNUPGHOME")
            os.environ["GNUPGHOME"] = empty_gnupg
            try:
                passed, total, failures = audit_parity.check_c(pr_mode=False)
            finally:
                if old is None:
                    os.environ.pop("GNUPGHOME", None)
                else:
                    os.environ["GNUPGHOME"] = old
        self.assertEqual(passed, 1, failures)
        self.assertEqual(total, 1)
        self.assertEqual(failures, [])

    def test_gate_c_allows_pull_request_preview_mode(self):
        with mock.patch.dict(os.environ, {"GITHUB_EVENT_NAME": "pull_request"}):
            passed, total, failures = audit_parity.check_c()
        self.assertEqual((passed, total, failures), (1, 1, []))

    def test_gate_c_parses_multiword_author_with_unit_separator(self):
        name_email, sig = audit_parity._parse_git_author_sig(
            "Dependabot Bot User\x1fbot@example.com\x1fG\n"
        )
        self.assertEqual(name_email, "Dependabot Bot User bot@example.com")
        self.assertEqual(sig, "G")

    def test_download_new_pdf_sanitizes_traversal_basename(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("src.rbi_pipeline.hf_enumerator.download_pdf", return_value=b"%PDF-1.7\nbody"):
                info = rbi_crawler.download_new_pdf(
                    "https://rbidocs.rbi.org.in/rdocs/%2e%2e%2f%2e%2e%2fetc%2fpasswd.pdf",
                    tmp,
                )
            self.assertEqual(os.path.dirname(info["local_path"]), tmp)
            self.assertEqual(os.path.basename(info["local_path"]), "passwd.pdf")
            self.assertTrue(os.path.exists(info["local_path"]))

    def test_dynamic_meta_description_and_twenty_topics(self):
        from src.rbi_pipeline import dynamic_meta
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        metrics = dynamic_meta.get_archive_metrics(repo_root)
        payload = dynamic_meta.build_repo_metadata_payload(metrics)
        self.assertGreaterEqual(len(payload["description"]), 120)
        self.assertLessEqual(len(payload["description"]), 160)
        self.assertEqual(payload["homepage"], "https://rbi-archive.pages.dev/")
        self.assertEqual(len(payload["topics"]), 20)
        self.assertEqual(len(set(payload["topics"])), 20)

    def test_generate_sync_commit_message_includes_all_endpoints_and_telemetry(self):
        with tempfile.TemporaryDirectory() as tmp:
            crawl_p = os.path.join(tmp, "crawl.json")
            reg_p = os.path.join(tmp, "reg.json")
            conv_p = os.path.join(tmp, "conv.json")
            hf_p = os.path.join(tmp, "hf.json")
            with open(crawl_p, "w", encoding="utf-8") as f:
                json.dump({
                    "endpoints": [
                        {"name": k, "url": v, "status": "OK", "http_status": 200, "total_found": 5, "new_count": 1 if k == "Press-Releases" else 0}
                        for k, v in rbi_crawler.RBI_INDEX_ENDPOINTS.items()
                    ],
                    "total_new": 1,
                }, f)
            with open(reg_p, "w", encoding="utf-8") as f:
                json.dump({"discovered_count": 1, "fresh_count": 1, "registered_count": 1, "skipped_count": 0, "hf_uploaded_count": 1}, f)
            with open(conv_p, "w", encoding="utf-8") as f:
                json.dump({
                    "converted_count": 1,
                    "total_pages": 3,
                    "native_pages": 2,
                    "ocr_pages": 1,
                    "engines_used": {"firecrawl-anydoc 0.2.4 + RapidOCR (PP-OCRv5 ONNX)": 1},
                    "verification_statuses": {"VERIFIED_LEVEL_5": 1},
                    "by_category": {"Press-Releases": 1},
                    "documents": [{
                        "doc_id": "64017",
                        "title": "Test Release",
                        "category": "Press-Releases",
                        "year": 2026,
                        "md_path": "data/Press-Releases/2026/test.md",
                        "pdf_url": "https://rbidocs.rbi.org.in/rdocs/test.pdf",
                        "hf_url": f"{constants.HF_DATASET_URL}/resolve/main/test.pdf",
                        "listing_url": "https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=64017",
                        "total_pages": 3,
                        "native_pages": 2,
                        "ocr_pages": 1,
                        "engine": "firecrawl-anydoc 0.2.4 + RapidOCR (PP-OCRv5 ONNX)",
                        "verification_status": "VERIFIED_LEVEL_5",
                        "status": "DONE",
                    }],
                }, f)
            with open(hf_p, "w", encoding="utf-8") as f:
                json.dump({"status": "OK", "remote_pdf_count": 88236, "new_count": 0}, f)

            msg = generate_sync_commit_message.build_commit_message(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                mode="sync",
                crawl_report_path=crawl_p,
                register_report_path=reg_p,
                conversion_report_path=conv_p,
                hf_report_path=hf_p,
            )
        for ep_url in rbi_crawler.RBI_INDEX_ENDPOINTS.values():
            self.assertIn(ep_url, msg)
        self.assertIn("https://rbi-archive.pages.dev/mcp", msg)
        self.assertIn("RapidOCR (PP-OCRv5 ONNX)", msg)
        self.assertIn("0 native + 1 OCR", msg.splitlines()[0])
        self.assertIn("12/12", msg)
        self.assertNotRegex(msg, r"\[[^\]]+\]\(https?://")
        self.assertNotRegex(msg, r"`https?://")
        self.assertNotIn("\u2014", msg)
        self.assertNotIn("\u2013", msg)

    def test_register_fail_on_all_skipped_returns_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            new_docs = os.path.join(tmp, "new.json")
            inv = os.path.join(tmp, "inv.jsonl")
            led = os.path.join(tmp, "led.csv")
            urls = os.path.join(tmp, "urls.txt")
            out = os.path.join(tmp, "reg.json")
            rep = os.path.join(tmp, "rep.json")
            with open(new_docs, "w", encoding="utf-8") as f:
                json.dump([{"pdf_url": "https://rbidocs.rbi.org.in/rdocs/bad.pdf"}], f)
            for p in (inv, led, urls):
                open(p, "w", encoding="utf-8").close()
            with mock.patch.object(rbi_crawler, "download_new_pdf", side_effect=rbi_crawler.CrawlError("fail")):
                rc = register_new_documents.main([
                    "--new-documents", new_docs,
                    "--inventory", inv,
                    "--ledger", led,
                    "--urls-file", urls,
                    "--out", out,
                    "--work-dir", tmp,
                    "--pdf-cache-dir", os.path.join(tmp, "pdfs"),
                    "--report-out", rep,
                    "--fail-on-all-skipped",
                ])
        self.assertEqual(rc, 1)

    def test_mphf_arena_handles_prime_padded_slots(self):
        # Test record counts where next_prime(n) > n (like 10 -> 11, 88288 -> 88289).
        with tempfile.TemporaryDirectory() as tmp:
            cat_dir = os.path.join(tmp, "manifest", "catalog")
            os.makedirs(cat_dir, exist_ok=True)
            cat_file = os.path.join(cat_dir, "2026.jsonl")
            with open(cat_file, "w", encoding="utf-8") as f:
                for i in range(10):
                    f.write(json.dumps({
                        "file_path": f"Press-Releases/2026/2026-11-20_Press-Release_{64000+i}_Doc_{i}.pdf",
                        "category": "Press-Releases",
                        "year": 2026,
                    }) + "\n")
            metrics = mphf_arena.build_mphf_arena(tmp)
        self.assertEqual(metrics["record_count"], 10)
        self.assertEqual(metrics["arena_bytes"], 6 * 11)

    def test_register_deduplicates_rbi_and_hf_mirror_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            new_docs = os.path.join(tmp, "new.json")
            inv = os.path.join(tmp, "inv.jsonl")
            led = os.path.join(tmp, "led.csv")
            urls = os.path.join(tmp, "urls.txt")
            out = os.path.join(tmp, "reg.json")
            rep = os.path.join(tmp, "rep.json")
            pdf_path = os.path.join(tmp, "PR1539.PDF")
            with open(pdf_path, "wb") as pf:
                pf.write(b"%PDF-1.4\n%test\n")

            hf_rel = "Press-Releases/2026/2026-11-20_Press-Release_64017_Conversion-Switch.pdf"
            with open(new_docs, "w", encoding="utf-8") as f:
                json.dump([
                    {
                        "pdf_url": f"{constants.HF_DATASET_URL}/resolve/main/{hf_rel}",
                        "file_path": hf_rel,
                        "source": "huggingface",
                    },
                    {
                        "pdf_url": "https://rbidocs.rbi.org.in/rdocs/PressRelease/PDFs/PR1539.PDF",
                        "listing_url": "https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=64017",
                        "headline": "Conversion/Switch",
                        "listing_date": "Nov 20, 2026",
                        "document_id": "64017",
                        "category": "Press-Releases",
                    },
                ], f)
            for p in (inv, led, urls):
                open(p, "w", encoding="utf-8").close()

            def fake_dl(url, dest_dir, timeout=180, retries=4):
                return {
                    "pdf_url": url,
                    "local_path": pdf_path,
                    "bytes": os.path.getsize(pdf_path),
                    "sha256": "a" * 64,
                }

            with mock.patch.object(rbi_crawler, "download_new_pdf", side_effect=fake_dl), \
                 mock.patch.object(rbi_crawler, "sync_new_to_hf") as mock_hf:
                rc = register_new_documents.main([
                    "--new-documents", new_docs,
                    "--inventory", inv,
                    "--ledger", led,
                    "--urls-file", urls,
                    "--out", out,
                    "--work-dir", tmp,
                    "--pdf-cache-dir", os.path.join(tmp, "pdfs"),
                    "--report-out", rep,
                    "--fail-on-all-skipped",
                ])
            self.assertEqual(rc, 0)
            mock_hf.assert_not_called()
            with open(out, encoding="utf-8") as fh:
                reg = json.load(fh)
            self.assertEqual(len(reg), 1)
            self.assertEqual(reg[0]["pdf_url"], "https://rbidocs.rbi.org.in/rdocs/PressRelease/PDFs/PR1539.PDF")
            self.assertTrue(reg[0]["hf_uploaded"])
            with open(rep, encoding="utf-8") as fh:
                report = json.load(fh)
            self.assertEqual(report["skipped_count"], 0)
            self.assertEqual(report["dedup_hf_matched"], 1)

    def test_build_aeo_faq_links_resolve_and_pass_style_linter(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as tmp:
            out_path = seo_aeo_engine.build_aeo_faq(tmp)
            with open(out_path, encoding="utf-8") as fh:
                content = fh.read()
            self.assertEqual(human_style_linter.lint_file(out_path), [])

        links = re.findall(r"\]\((\.\./\.\./[^)]+)\)", content)
        self.assertEqual(len(links), 12)
        router_dir = os.path.join(repo_root, "index", "agent_router")
        for url in links:
            self.assertNotIn(" ", url)
            self.assertNotIn("(", url)
            self.assertNotIn(")", url)
            target = os.path.normpath(os.path.join(router_dir, urllib.parse.unquote(url)))
            check_path = f"\\\\?\\{os.path.abspath(target)}" if os.name == "nt" else target
            self.assertTrue(os.path.exists(check_path), f"Missing target: {target}")

    def test_manifest_io_sharded_and_single_file_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            led_dir = os.path.join(tmp, "manifest", "ledger")
            inv_dir = os.path.join(tmp, "manifest", "inventory")
            cat_dir = os.path.join(tmp, "manifest", "catalog")
            os.makedirs(cat_dir, exist_ok=True)
            rows_led = [
                {"file_path": "Circulars/2026/a.pdf", "md_path": "data/Circulars/2026/a.md", "year": "2026", "status": "DONE", "pdf_sha256": "1" * 64},
                {"file_path": "Circulars/2027/b.pdf", "md_path": "data/Circulars/2027/b.md", "year": "2027", "status": "PENDING", "pdf_sha256": "2" * 64},
            ]
            rows_inv = [
                {"file_path": "Circulars/2026/a.pdf", "year": 2026, "category": "Circulars", "pdf_url": "https://rbidocs.rbi.org.in/a.pdf"},
                {"file_path": "Circulars/2027/b.pdf", "year": 2027, "category": "Circulars", "pdf_url": "https://rbidocs.rbi.org.in/b.pdf"},
            ]
            manifest_io.write_ledger_rows(led_dir, rows_led)
            manifest_io.write_inventory_rows(inv_dir, rows_inv)
            manifest_io.write_inventory_rows(cat_dir, rows_inv)
            self.assertEqual(len(manifest_io.read_ledger_rows(led_dir)), 2)
            self.assertEqual(len(manifest_io.read_inventory_rows(inv_dir)), 2)
            self.assertTrue(os.path.exists(os.path.join(led_dir, "2027.csv")))
            idx_path = manifest_io.write_shard_index(tmp)
            with open(idx_path, encoding="utf-8") as fh:
                sidx = json.load(fh)
            self.assertEqual(sidx["ledger"]["total_rows"], 2)
            self.assertEqual(sidx["inventory"]["total_rows"], 2)
            single_led = os.path.join(tmp, "legacy.csv")
            single_inv = os.path.join(tmp, "legacy.jsonl")
            manifest_io.write_ledger_rows(single_led, rows_led)
            manifest_io.write_inventory_rows(single_inv, rows_inv)
            parity = manifest_io.verify_migration(single_led, led_dir, single_inv, inv_dir)
            self.assertEqual(parity["ledger_rows"], 2)
            self.assertEqual(parity["inventory_rows"], 2)

    def test_constants_and_dynamic_year_rollover(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat_dir = os.path.join(tmp, "manifest", "catalog")
            os.makedirs(cat_dir, exist_ok=True)
            with open(os.path.join(cat_dir, "2027.jsonl"), "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"category": "Circulars", "year": 2027, "status": "DONE"}) + "\n")
            from collections import Counter
            indexer._build_llms_txt(tmp, 1, 1, Counter({"Circulars": 1}), Counter({"Circulars": 1}))
            indexer._build_llms_full_txt(tmp, Counter({2027: 1}), Counter({2027: 1}))
            meta = metadata_sync.compute_live_metadata(tmp)
            self.assertEqual(meta["year_max"], 2027)
            for fn in ("llms.txt", "llms-full.txt"):
                with open(os.path.join(tmp, fn), encoding="utf-8") as fh:
                    txt = fh.read()
                self.assertIn("2027.jsonl", txt)
                self.assertIn(constants.DISPLAY_NAME, txt)
                self.assertNotIn("1991-2026", txt)

    def test_crawler_classifies_document_host_403_and_logs_waf_title(self):
        with mock.patch.object(rbi_crawler, "_http_get", side_effect=rbi_crawler.CrawlError("HTTP 403", status=403)):
            recs, tel = rbi_crawler.crawl_index_records("Document-Host", rbi_crawler.RBI_INDEX_ENDPOINTS["Document-Host"])
        self.assertEqual(recs, [])
        self.assertEqual(tel["status"], "NO_DIRECTORY_LISTING")
        self.assertEqual(tel["http_status"], 403)

        waf_resp = mock.Mock(status_code=200, text="<html><head><title>Request Rejected</title></head><body>blocked</body></html>", headers={})
        with mock.patch.object(rbi_crawler, "_http_get", return_value=waf_resp):
            recs2, tel2 = rbi_crawler.crawl_index_records("Master-Circulars", rbi_crawler.RBI_INDEX_ENDPOINTS["Master-Circulars"])
        self.assertEqual(recs2, [])
        self.assertEqual(tel2["status"], "WARN_EMPTY")
        self.assertIn("Request Rejected", tel2["error"])

    def test_snapshot_traffic_merges_days_idempotently_and_handles_403(self):
        with tempfile.TemporaryDirectory() as tmp:
            hist_p = os.path.join(tmp, "traffic.json")
            md_p = os.path.join(tmp, "TRAFFIC.md")
            hist = snapshot_traffic.load_history(hist_p)
            snapshot_traffic.merge_traffic_data(
                hist,
                clones_payload={"clones": [{"timestamp": "2026-12-30T00:00:00Z", "count": 20, "uniques": 15}]},
                views_payload={"views": [{"timestamp": "2026-12-30T00:00:00Z", "count": 4, "uniques": 2}]},
                hf_payload={"downloads": 58938, "likes": 2, "pdf_count": 88638, "gated": "auto", "lastModified": "2026-12-31T09:54:58Z"},
                snapshot_day="2026-12-31",
                github_status="OK",
                hf_status="OK",
            )
            # Re-merging same day with lower count must not shrink or double-count.
            snapshot_traffic.merge_traffic_data(
                hist,
                clones_payload={"clones": [{"timestamp": "2026-12-30T00:00:00Z", "count": 10, "uniques": 8}, {"timestamp": "2026-12-31T00:00:00Z", "count": 131, "uniques": 34}]},
                views_payload={"views": [{"timestamp": "2026-12-31T00:00:00Z", "count": 9, "uniques": 2}]},
                github_status="FORBIDDEN_NEEDS_ADMIN_READ",
            )
            self.assertEqual(hist["lifetime_totals"]["total_clones"], 151)
            self.assertEqual(hist["lifetime_totals"]["total_views"], 13)
            self.assertEqual(hist["lifetime_totals"]["hf_latest_downloads_30d"], 58938)
            snapshot_traffic.write_outputs(hist, hist_p, md_p)
            self.assertEqual(human_style_linter.lint_file(md_p), [])


if __name__ == "__main__":
    unittest.main()
