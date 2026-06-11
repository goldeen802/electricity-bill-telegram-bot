import json
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))
from reading_extractor import ReadingExtractor

CONFIG = {
    "rooms": ["Big Room", "Single Room", "Small Room"],
    "room_keywords": {
        "Big Room":    ["br"],
        "Single Room": ["sr1"],
        "Small Room":  ["sr2"],
    },
}


class TestReadingExtractor(unittest.TestCase):

    def setUp(self):
        self.extractor = ReadingExtractor(CONFIG)
        self.test_dir = Path(__file__).parent

    # --- keyword-based ---

    def test_parse_with_kwh_unit(self):
        result = self.extractor.parse_message("SR1 90 kWh")
        self.assertEqual(result, [("Single Room", 90)])

    def test_parse_lowercase_kwh(self):
        result = self.extractor.parse_message("sr2 60kwh")
        self.assertEqual(result, [("Small Room", 60)])

    def test_old_words_no_longer_match(self):
        # "big", "small", "single" used to match — now they must NOT
        for noise in ["Big Room 150", "Single 90", "small 60",
                      "the small dog ate 5 biscuits", "big thanks 100%"]:
            self.assertEqual(self.extractor.parse_message(noise), [],
                             f"Unexpected match in: {noise!r}")

    # --- acronyms ---

    def test_parse_br_uppercase(self):
        result = self.extractor.parse_message("BR 3069")
        self.assertEqual(result, [("Big Room", 3069)])

    def test_parse_br_lowercase(self):
        result = self.extractor.parse_message("br 3069")
        self.assertEqual(result, [("Big Room", 3069)])

    def test_parse_sr1_uppercase(self):
        result = self.extractor.parse_message("SR1 1290")
        self.assertEqual(result, [("Single Room", 1290)])

    def test_parse_sr1_lowercase(self):
        result = self.extractor.parse_message("sr1 1290")
        self.assertEqual(result, [("Single Room", 1290)])

    def test_parse_sr2_uppercase(self):
        result = self.extractor.parse_message("SR2 2960")
        self.assertEqual(result, [("Small Room", 2960)])

    def test_parse_sr2_mixed_case(self):
        result = self.extractor.parse_message("Sr2 2960")
        self.assertEqual(result, [("Small Room", 2960)])

    def test_parse_acronyms_combined(self):
        result = self.extractor.parse_message("BR 3069, SR1 1290, SR2 2960")
        result_dict = dict(result)
        self.assertEqual(result_dict["Big Room"], 3069)
        self.assertEqual(result_dict["Single Room"], 1290)
        self.assertEqual(result_dict["Small Room"], 2960)

    def test_parse_acronyms_combined_lowercase(self):
        result = self.extractor.parse_message("br 3069 sr1 1290 sr2 2960")
        result_dict = dict(result)
        self.assertEqual(result_dict["Big Room"], 3069)
        self.assertEqual(result_dict["Single Room"], 1290)
        self.assertEqual(result_dict["Small Room"], 2960)

    # --- glued (no separator between keyword and number) ---

    def test_parse_sr1_glued(self):
        result = self.extractor.parse_message("SR11349")
        self.assertEqual(result, [("Single Room", 1349)])

    def test_parse_sr2_glued(self):
        result = self.extractor.parse_message("SR23143")
        self.assertEqual(result, [("Small Room", 3143)])

    def test_parse_br_glued(self):
        result = self.extractor.parse_message("BR3069")
        self.assertEqual(result, [("Big Room", 3069)])

    def test_parse_glued_combined(self):
        result = dict(self.extractor.parse_message("BR3069 SR11290 SR22960"))
        self.assertEqual(result["Big Room"], 3069)
        self.assertEqual(result["Single Room"], 1290)
        self.assertEqual(result["Small Room"], 2960)

    def test_parse_separators_hyphen_colon(self):
        self.assertEqual(self.extractor.parse_message("SR1-1349"), [("Single Room", 1349)])
        self.assertEqual(self.extractor.parse_message("SR1:1349"), [("Single Room", 1349)])

    def test_br_does_not_match_inside_word(self):
        # "abbreviation" contains "br" as substring — must not trigger Big Room
        result = self.extractor.parse_message("abbreviation 3069")
        self.assertEqual(result, [])

    # --- no match cases ---

    def test_parse_no_numbers(self):
        result = self.extractor.parse_message("Ok noted")
        self.assertEqual(result, [])

    def test_parse_bare_number_no_keyword(self):
        result = self.extractor.parse_message("3069")
        self.assertEqual(result, [])

    # --- manifest extraction ---

    def test_extract_from_manifest_all_present(self):
        manifest_path = self.test_dir / "sample_messages_manifest.json"
        readings = self.extractor.extract_from_manifest(str(manifest_path))
        self.assertEqual(readings["Big Room"], 3069)
        self.assertEqual(readings["Single Room"], 1290)
        self.assertEqual(readings["Small Room"], 2960)
        missing = [r for r, v in readings.items() if v is None]
        self.assertEqual(missing, [])

    def test_extract_from_manifest_partial(self):
        partial = {
            "group": "BH Electricity Bill",
            "generated_at": "2026-05-23T10:00:00",
            "items": [
                {"type": "text", "sender": "Alice", "timestamp": "2026-05-20T09:05:00", "message_text": "BR 3069"},
                {"type": "text", "sender": "Bob",   "timestamp": "2026-05-20T09:12:00", "message_text": "SR1 1290"},
            ],
        }
        import tempfile, os
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(partial, f)
            tmp_path = f.name
        try:
            readings = self.extractor.extract_from_manifest(tmp_path)
            self.assertEqual(readings["Big Room"], 3069)
            self.assertEqual(readings["Single Room"], 1290)
            self.assertIsNone(readings["Small Room"])
            missing = [r for r, v in readings.items() if v is None]
            self.assertEqual(missing, ["Small Room"])
        finally:
            os.unlink(tmp_path)

    def test_pdf_items_ignored(self):
        manifest = {
            "group": "BH Electricity Bill",
            "generated_at": "2026-05-23T10:00:00",
            "items": [
                {"type": "pdf", "sender": "Alice", "timestamp": "2026-05-20T10:00:00",
                 "file": "data/raw/bill.pdf", "message_text": "April bill"},
            ],
        }
        import tempfile, os
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(manifest, f)
            tmp_path = f.name
        try:
            readings = self.extractor.extract_from_manifest(tmp_path)
            self.assertTrue(all(v is None for v in readings.values()))
        finally:
            os.unlink(tmp_path)


if __name__ == "__main__":
    unittest.main()
