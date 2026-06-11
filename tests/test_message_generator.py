import json
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))
from message_generator import generate_messages

CONFIG = {
    "room_contacts": {
        "Big Room":    ["60111111111", "60222222222", "60333333333"],
        "Single Room": ["60444444444"],
        "Small Room":  ["60555555555", "60666666666", "60777777777"],
    },
    "messaging": {
        "house_fund_amount": 50,
        "qr_image_path": "assets/maybank_qr.jpeg",
        "message_template": (
            "Hi brother, can pay this month house fund to the QR code above. "
            "The amount you need to pay is {house_fund}(this month house fund) + "
            "{aircon:.2f} (aircon) = {total:.2f}. "
            "Can screenshot to me the receipt after the payment, thanks!"
        ),
    },
}

SAMPLE_SPLIT = {
    "billing_period_start": "2026-04-04",
    "billing_period_end": "2026-05-03",
    "total_amount": 340.9,
    "total_kwh": 794,
    "split": {
        "Big Room":    {"total_charge": 86.73, "per_person": 28.91, "num_people": 3},
        "Single Room": {"total_charge": 42.75, "per_person": 42.75, "num_people": 1},
        "Small Room":  {"total_charge": 87.73, "per_person": 29.24, "num_people": 3},
    },
}


class TestMessageGenerator(unittest.TestCase):

    def setUp(self):
        self.messages = generate_messages(SAMPLE_SPLIT, CONFIG)

    def test_generates_one_message_per_room(self):
        self.assertEqual(len(self.messages), 3)
        rooms = {m["room"] for m in self.messages}
        self.assertEqual(rooms, {"Big Room", "Single Room", "Small Room"})

    def test_total_is_house_fund_plus_aircon(self):
        for msg in self.messages:
            expected = round(50 + msg["aircon_per_person"], 2)
            self.assertAlmostEqual(msg["total"], expected, places=2)

    def test_big_room_values(self):
        msg = next(m for m in self.messages if m["room"] == "Big Room")
        self.assertEqual(msg["house_fund"], 50)
        self.assertAlmostEqual(msg["aircon_per_person"], 28.91, places=2)
        self.assertAlmostEqual(msg["total"], 78.91, places=2)

    def test_single_room_values(self):
        msg = next(m for m in self.messages if m["room"] == "Single Room")
        self.assertAlmostEqual(msg["total"], 92.75, places=2)

    def test_small_room_values(self):
        msg = next(m for m in self.messages if m["room"] == "Small Room")
        self.assertAlmostEqual(msg["aircon_per_person"], 29.24, places=2)
        self.assertAlmostEqual(msg["total"], 79.24, places=2)

    def test_message_text_contains_amounts(self):
        for msg in self.messages:
            text = msg["text"]
            self.assertIn("50", text)
            self.assertIn(f"{msg['aircon_per_person']:.2f}", text)
            self.assertIn(f"{msg['total']:.2f}", text)

    def test_message_text_format(self):
        msg = next(m for m in self.messages if m["room"] == "Small Room")
        expected = (
            "Hi brother, can pay this month house fund to the QR code above. "
            "The amount you need to pay is 50(this month house fund) + "
            "29.24 (aircon) = 79.24. "
            "Can screenshot to me the receipt after the payment, thanks!"
        )
        self.assertEqual(msg["text"], expected)

    def test_recipients_populated_from_config(self):
        msg = next(m for m in self.messages if m["room"] == "Big Room")
        self.assertEqual(msg["recipients"], ["60111111111", "60222222222", "60333333333"])

    def test_num_people_matches_split_data(self):
        for msg in self.messages:
            room = msg["room"]
            expected = SAMPLE_SPLIT["split"][room]["num_people"]
            self.assertEqual(msg["num_people"], expected)

    def test_recipients_count_matches_num_people(self):
        for msg in self.messages:
            self.assertEqual(len(msg["recipients"]), msg["num_people"])

    def test_recipients_empty_when_room_contacts_missing(self):
        cfg = {k: v for k, v in CONFIG.items() if k != "room_contacts"}
        msgs = generate_messages(SAMPLE_SPLIT, cfg)
        for msg in msgs:
            self.assertEqual(msg["recipients"], [])

    def test_configurable_house_fund(self):
        cfg = {**CONFIG, "messaging": {**CONFIG["messaging"], "house_fund_amount": 60}}
        msgs = generate_messages(SAMPLE_SPLIT, cfg)
        small = next(m for m in msgs if m["room"] == "Small Room")
        self.assertEqual(small["house_fund"], 60)
        self.assertAlmostEqual(small["total"], 89.24, places=2)
        self.assertIn("60", small["text"])


if __name__ == "__main__":
    unittest.main()
