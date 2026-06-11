import unittest
from datetime import date, timedelta
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))
from whatsapp_scraper import _parse_date_separator, _make_pdf_filename, build_manifest


class TestParseDateSeparator(unittest.TestCase):

    def test_today(self):
        result = _parse_date_separator("Today")
        self.assertEqual(result, date.today().isoformat())

    def test_yesterday(self):
        result = _parse_date_separator("Yesterday")
        self.assertEqual(result, (date.today() - timedelta(days=1)).isoformat())

    def test_full_date(self):
        result = _parse_date_separator("May 23, 2026")
        self.assertEqual(result, "2026-05-23")

    def test_case_insensitive(self):
        result = _parse_date_separator("today")
        self.assertEqual(result, date.today().isoformat())

    def test_unknown_fallback(self):
        result = _parse_date_separator("Semalam")   # unrecognised text
        self.assertIsNotNone(result)                # returns something, not crash


class TestMakePdfFilename(unittest.TestCase):

    def test_may_2026(self):
        self.assertEqual(_make_pdf_filename("2026-05-04"), "tnb_bill_may2026.pdf")

    def test_january(self):
        self.assertEqual(_make_pdf_filename("2026-01-10"), "tnb_bill_jan2026.pdf")


class TestBuildManifest(unittest.TestCase):

    def setUp(self):
        self.items = [
            {
                "type": "pdf",
                "file": "data/raw/tnb_bill_may2026.pdf",
                "sender": "Alice Tan",
                "timestamp": "2026-05-04T00:00:00",
                "message_text": "May 2026 TNB bill",
            },
            {
                "type": "text",
                "sender": "Bob Lee",
                "timestamp": "2026-05-20T09:12:00",
                "message_text": "90 kWh",
            },
        ]

    def test_manifest_has_group_name(self):
        result = build_manifest(self.items, group_name="BH Electricity Bill")
        self.assertEqual(result["group"], "BH Electricity Bill")

    def test_manifest_has_items(self):
        result = build_manifest(self.items, group_name="BH Electricity Bill")
        self.assertEqual(len(result["items"]), 2)

    def test_manifest_has_generated_at(self):
        result = build_manifest(self.items, group_name="BH Electricity Bill")
        self.assertIn("generated_at", result)

    def test_pdf_item_structure(self):
        result = build_manifest(self.items, group_name="BH Electricity Bill")
        pdf = next(i for i in result["items"] if i["type"] == "pdf")
        for key in ["type", "file", "sender", "timestamp", "message_text"]:
            self.assertIn(key, pdf)

    def test_text_item_structure(self):
        result = build_manifest(self.items, group_name="BH Electricity Bill")
        txt = next(i for i in result["items"] if i["type"] == "text")
        for key in ["type", "sender", "timestamp", "message_text"]:
            self.assertIn(key, txt)


class TestIntegration(unittest.TestCase):

    def test_live_scrape(self):
        """
        Integration test: opens real browser, scrapes real group.
        Run with: pytest tests/test_whatsapp_scraper.py::TestIntegration -v -s
        Skipped in normal runs.
        """
        import os
        if not os.getenv("RUN_LIVE_TESTS"):
            self.skipTest("Set RUN_LIVE_TESTS=1 to run live browser tests.")

        import json
        with open("config.json", encoding="utf-8") as f:
            config = json.load(f)

        from whatsapp_scraper import run_scraper
        run_scraper(config)

        manifest_path = Path(config["paths"]["raw"]) / "manifest.json"
        self.assertTrue(manifest_path.exists())

        with open(manifest_path, encoding="utf-8") as f:
            manifest = json.load(f)

        self.assertEqual(manifest["group"], config["whatsapp_group_name"])
        self.assertIsInstance(manifest["items"], list)


if __name__ == "__main__":
    unittest.main()
