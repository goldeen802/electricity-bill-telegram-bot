import unittest
import tempfile
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))
from whatsapp_sender import validate


SAMPLE_MESSAGES = [
    {"room": "Big Room",    "recipients": ["60111111111", "60222222222", "60333333333"], "num_people": 3, "text": "..."},
    {"room": "Single Room", "recipients": ["60444444444"], "num_people": 1, "text": "..."},
    {"room": "Small Room",  "recipients": ["60555555555", "60666666666", "60777777777"], "num_people": 3, "text": "..."},
]


class TestValidate(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.messages_path = os.path.join(self.tmp, "messages.json")
        self.qr_path = os.path.join(self.tmp, "qr.jpeg")
        open(self.messages_path, "w").close()
        open(self.qr_path, "w").close()

    def test_no_errors_when_all_valid(self):
        errors = validate(SAMPLE_MESSAGES, self.qr_path, self.messages_path)
        self.assertEqual(errors, [])

    def test_missing_messages_file(self):
        errors = validate(SAMPLE_MESSAGES, self.qr_path, "/nonexistent/messages.json")
        self.assertTrue(any("messages.json not found" in e for e in errors))

    def test_missing_qr_image(self):
        errors = validate(SAMPLE_MESSAGES, "/nonexistent/qr.jpeg", self.messages_path)
        self.assertTrue(any("QR image not found" in e for e in errors))

    def test_recipient_count_mismatch(self):
        msgs = [
            {"room": "Big Room", "recipients": ["60111111111", "60222222222"], "num_people": 3, "text": "..."},
        ]
        errors = validate(msgs, self.qr_path, self.messages_path)
        self.assertTrue(any("Big Room" in e and "3 people" in e and "2 phone" in e for e in errors))

    def test_multiple_mismatched_rooms_each_error(self):
        msgs = [
            {"room": "Big Room",   "recipients": ["60111111111"], "num_people": 3, "text": "..."},
            {"room": "Small Room", "recipients": ["60555555555", "60666666666"], "num_people": 3, "text": "..."},
        ]
        errors = validate(msgs, self.qr_path, self.messages_path)
        self.assertTrue(any("Big Room" in e for e in errors))
        self.assertTrue(any("Small Room" in e for e in errors))

    def test_single_room_correct_count(self):
        msgs = [{"room": "Single Room", "recipients": ["60444444444"], "num_people": 1, "text": "..."}]
        errors = validate(msgs, self.qr_path, self.messages_path)
        self.assertEqual(errors, [])

    def test_error_message_mentions_fix_location(self):
        msgs = [{"room": "Big Room", "recipients": [], "num_people": 3, "text": "..."}]
        errors = validate(msgs, self.qr_path, self.messages_path)
        self.assertTrue(any("config.json" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
