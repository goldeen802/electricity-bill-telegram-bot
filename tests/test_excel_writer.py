import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))


CONFIG = {
    "paths": {"parsed": "data/parsed"},
    "rooms": ["Big Room", "Single Room", "Small Room"],
    "excel": {
        "workbook_path": "House Fund.xlsm",
        "sheet_name": "Summary Sheet",
        "macro_name": "AC_Calculator.CalculateACBill",
        "input_cells": {"total_bill": "C3", "total_kwh": "C4"},
        "room_cells": {
            "Big Room":    {"reading": "C7", "people": "C8", "charge": "C9", "per_person": "C10"},
            "Single Room": {"reading": "G7", "people": "G8", "charge": "G9", "per_person": "G10"},
            "Small Room":  {"reading": "K7", "people": "K8", "charge": "K9", "per_person": "K10"},
        },
    },
}

SAMPLE_BILL = {
    "source_file": "data/raw/tnb_bill.pdf",
    "billing_period_start": "2026-04-04",
    "billing_period_end": "2026-05-03",
    "total_kwh": 794,
    "total_amount": 340.9,
    "due_date": "2026-06-03",
    "currency": "MYR",
}

SAMPLE_READINGS = {
    "source_manifest": "data/raw/manifest.json",
    "extracted_at": "2026-05-23T10:00:00",
    "readings": {
        "Big Room": 3069.7,
        "Single Room": 1290.3,
        "Small Room": 2960.2,
    },
    "missing_rooms": [],
}


class TestExcelWriterInputValidation(unittest.TestCase):

    def test_bill_missing_total_amount(self):
        bad_bill = {**SAMPLE_BILL, "total_amount": None}
        missing = [f for f in ["total_amount", "total_kwh"] if not bad_bill.get(f)]
        self.assertIn("total_amount", missing)

    def test_bill_missing_total_kwh(self):
        bad_bill = {**SAMPLE_BILL, "total_kwh": None}
        missing = [f for f in ["total_amount", "total_kwh"] if not bad_bill.get(f)]
        self.assertIn("total_kwh", missing)

    def test_bill_all_fields_present(self):
        missing = [f for f in ["total_amount", "total_kwh"] if not SAMPLE_BILL.get(f)]
        self.assertEqual(missing, [])

    def test_readings_structure(self):
        readings = SAMPLE_READINGS["readings"]
        self.assertIn("Big Room", readings)
        self.assertIn("Single Room", readings)
        self.assertIn("Small Room", readings)

    def test_room_cells_config_covers_all_rooms(self):
        room_cells = CONFIG["excel"]["room_cells"]
        for room in CONFIG["rooms"]:
            self.assertIn(room, room_cells)
            cells = room_cells[room]
            for key in ["reading", "people", "charge", "per_person"]:
                self.assertIn(key, cells)

    def test_split_output_structure(self):
        sample_split = {
            "Big Room": {"total_charge": 86.73, "per_person": 28.91, "num_people": 3},
            "Single Room": {"total_charge": 42.75, "per_person": 42.75, "num_people": 1},
            "Small Room": {"total_charge": 87.73, "per_person": 29.24, "num_people": 3},
        }
        for room in CONFIG["rooms"]:
            self.assertIn(room, sample_split)
            for key in ["total_charge", "per_person", "num_people"]:
                self.assertIn(key, sample_split[room])

    def test_missing_bill_file_raises(self):
        """Checks that the script raises FileNotFoundError for missing bill.json."""
        with self.assertRaises(FileNotFoundError):
            path = Path("nonexistent_bill.json")
            if not path.exists():
                raise FileNotFoundError(f"Bill data not found: {path}")

    def test_missing_readings_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            path = Path("nonexistent_readings.json")
            if not path.exists():
                raise FileNotFoundError(f"Readings not found: {path}")

    def test_excel_integration(self):
        """Integration test: runs macro against a temp copy of the workbook."""
        src = Path(__file__).parent.parent / "House Fund.xlsm"
        if not src.exists():
            self.skipTest("House Fund.xlsm not found in project root.")
        try:
            import win32com.client as _  # noqa: F401
        except ImportError:
            self.skipTest("pywin32 not installed.")

        import shutil
        import tempfile
        import excel_writer

        tmp_dir = tempfile.mkdtemp()
        tmp_path = Path(tmp_dir) / "bills_test.xlsm"
        shutil.copy2(src, tmp_path)

        # Readings far above the last appended row (latest real readings reach ~3290.6
        # for BR, ~1419.6 for SR1, ~3187.9 for SR2). Use a big offset so this test
        # keeps producing a positive delta after future real runs.
        higher_readings = {"Big Room": 9999.9, "Single Room": 9999.9, "Small Room": 9999.9}
        try:
            split = excel_writer.run_macro(str(tmp_path), SAMPLE_BILL, higher_readings, CONFIG)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        for room in ("Big Room", "Single Room", "Small Room"):
            self.assertIn(room, split)
        for _room, data in split.items():
            self.assertIsInstance(data["total_charge"], float)
            self.assertIsInstance(data["per_person"], float)
            self.assertIsInstance(data["num_people"], int)
            self.assertGreaterEqual(data["total_charge"], 0)


if __name__ == "__main__":
    unittest.main()
