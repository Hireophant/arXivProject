"""Test M2 log export to TXT."""

import json
import tempfile
import unittest
from pathlib import Path

from src.m2.export_log import generate_txt_report


class ExportLogTests(unittest.TestCase):
    def test_generate_txt_report_creates_structured_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            stats = {
                "parser_schema_version": 3,
                "papers_requested": 2,
                "papers_processed": 2,
                "parse_success_rate": 1.0,
                "versions_requested": 3,
                "versions_parsed": 2,
                "empty_versions": 1,
                "elements_before_dedup": 500,
                "elements_after_dedup": 400,
                "bibtex_entries_before_dedup": 60,
                "bibtex_entries_after_dedup": 45,
                "wall_time_s": 1.25,
                "avg_seconds_per_processed_paper": 0.625,
                "peak_ram_mb": 150.0,
                "avg_ram_mb": 120.0,
                "output_bytes": 102400,
                "workers": 2,
            }
            (tmp_path / "m2_stats.json").write_text(json.dumps(stats), encoding="utf-8")

            paper_stats = [
                {
                    "arxiv_id": "2602-00001",
                    "versions_seen": 2,
                    "versions_parsed": 2,
                    "empty_versions": [],
                    "elements_before_dedup": 300,
                    "elements_after_dedup": 240,
                    "bibtex_entries_before_dedup": 40,
                    "bibtex_entries_after_dedup": 30,
                    "kind_counts_before_dedup": {"sentence": 200, "formula": 100},
                    "bibtex_source_counts_before_dedup": {"bib": 40},
                },
                {
                    "arxiv_id": "2602-00002",
                    "versions_seen": 1,
                    "versions_parsed": 0,
                    "empty_versions": [1],
                    "elements_before_dedup": 200,
                    "elements_after_dedup": 160,
                    "bibtex_entries_before_dedup": 20,
                    "bibtex_entries_after_dedup": 15,
                    "kind_counts_before_dedup": {"sentence": 150, "formula": 50},
                    "bibtex_source_counts_before_dedup": {"embedded": 20},
                },
            ]
            with (tmp_path / "paper_stats.jsonl").open("w", encoding="utf-8") as f:
                for p in paper_stats:
                    f.write(json.dumps(p) + "\n")

            txt = generate_txt_report(tmp_path, dataset_name="TestDataset")

            self.assertIn("MILESTONE 2 — PARSING AUDIT, BENCHMARK & COMPARISON LOG", txt)
            self.assertIn("Dataset Name          : TestDataset", txt)
            self.assertIn("Papers Requested                : 2", txt)
            self.assertRegex(txt, r"Run Completion Rate\s+: 100\.00%")
            self.assertIn("Elements (Before Dedup)         : 500", txt)
            self.assertIn("Elements (After Dedup)          : 400", txt)
            self.assertIn("2602-00001", txt)
            self.assertIn("2602-00002", txt)
            self.assertIn("sentence", txt)
            self.assertIn("END OF MILESTONE 2 AUDIT REPORT", txt)

    def test_missing_summary_does_not_invent_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "paper_stats.jsonl").write_text(json.dumps({
                "arxiv_id": "2602-00001",
                "versions_seen": 2,
                "versions_parsed": 1,
                "empty_versions": [2],
                "version_status": {"1": "parsed", "2": "blocked_input"},
            }) + "\n", encoding="utf-8")
            report = generate_txt_report(root)
        self.assertRegex(report, r"Run Completion Rate\s+: N/A")
        self.assertIn("2602-00001     | 1/2    | partial", report)
        self.assertIn("blocked_input=1", report)


if __name__ == "__main__":
    unittest.main()
