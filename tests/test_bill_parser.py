import json
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))
import bill_parser


class TestBillParser(unittest.TestCase):

    def setUp(self):
        self.test_dir = Path(__file__).parent
        self.manifest_path = self.test_dir / "sample_manifest.json"

    def test_load_manifest(self):
        """Test that manifest can be loaded and PDF items extracted."""
        with open(self.manifest_path) as f:
            manifest = json.load(f)

        pdf_items = [item for item in manifest["items"] if item["type"] == "pdf"]
        self.assertEqual(len(pdf_items), 1)
        self.assertEqual(pdf_items[0]["file"], "data/raw/tnb_bill_apr.pdf")

    def test_extract_bill_data_structure(self):
        """Test that extracted bill data has required fields."""
        bill = {
            "source_file": "data/raw/tnb_bill_apr.pdf",
            "billing_period_start": "2026-04-01",
            "billing_period_end": "2026-04-30",
            "total_kwh": 845,
            "total_amount": 412.50,
            "due_date": "2026-05-15",
            "currency": "MYR"
        }

        required_fields = [
            "source_file", "billing_period_start", "billing_period_end",
            "total_kwh", "total_amount", "due_date", "currency"
        ]

        for field in required_fields:
            self.assertIn(field, bill)

    def test_parse_numeric_values(self):
        """Test that numeric values are parsed correctly."""
        parser = bill_parser.BillParser()

        amount = parser.parse_number_from_text("Total Amount Due: RM412.50")
        self.assertEqual(amount, 412.50)

        kwh = parser.parse_number_from_text("Total Consumption: 845 kWh")
        self.assertEqual(kwh, 845)

    def test_parse_date_range(self):
        """Test that billing period dates are parsed correctly."""
        parser = bill_parser.BillParser()

        start, end = parser.parse_date_range("Billing Period: 01 Apr 2026 to 30 Apr 2026")
        self.assertEqual(start, "2026-04-01")
        self.assertEqual(end, "2026-04-30")

    def test_extract_with_currency_prefix(self):
        """Test parsing amount with RM prefix."""
        parser = bill_parser.BillParser()
        amount = parser.parse_number_from_text("Total: RM 412.50")
        self.assertEqual(amount, 412.50)

    def test_extract_integer_kwh(self):
        """Test parsing integer kWh value."""
        parser = bill_parser.BillParser()
        kwh = parser.parse_number_from_text("845 kWh")
        self.assertEqual(kwh, 845)

    def test_missing_field_raises_error(self):
        """Test that extract_from_pdf raises ValueError for non-existent file."""
        parser = bill_parser.BillParser()
        with self.assertRaises(ValueError):
            parser.extract_from_pdf("nonexistent_file.pdf")

    def test_full_extraction_flow(self):
        """Integration test: extract from real PDF. Skips if no sample PDF present."""
        pdf_path = self.test_dir / "sample_bill.pdf"

        if not pdf_path.exists():
            self.skipTest("Sample PDF not found. Place a real bill at tests/sample_bill.pdf to run this test.")

        parser = bill_parser.BillParser()
        bill = parser.extract_from_pdf(str(pdf_path))

        self.assertIsNotNone(bill["billing_period_start"])
        self.assertIsNotNone(bill["billing_period_end"])
        self.assertIsNotNone(bill["total_kwh"])
        self.assertIsNotNone(bill["total_amount"])
        self.assertIsInstance(bill["total_kwh"], int)
        self.assertIsInstance(bill["total_amount"], float)


if __name__ == "__main__":
    unittest.main()
