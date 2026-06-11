import json
import re
import sys
from pathlib import Path
from datetime import datetime


class ReadingExtractor:
    def __init__(self, config):
        self.rooms = config["rooms"]
        self.room_keywords = config["room_keywords"]

    def extract_numbers(self, text):
        results = []
        for m in re.finditer(r'\b(\d+(?:\.\d+)?)\s*(?:kwh)?\b', text, re.IGNORECASE):
            results.append((float(m.group(1)), m.start()))
        return results

    def find_room_keywords(self, text):
        lower_text = text.lower()
        results = []
        for room, keywords in self.room_keywords.items():
            for kw in keywords:
                m = re.search(r'\b' + re.escape(kw.lower()) + r'\b', lower_text)
                if m:
                    results.append((room, m.start()))
                    break
        return results

    @staticmethod
    def _to_kwh(v):
        return int(v) if v == int(v) else float(v)

    def parse_message(self, message_text):
        lower_text = message_text.lower()
        seen_rooms = {}

        # Phase 1: keyword directly followed by its number. The separators are
        # optional, so "SR1 1349", "SR1-1349", "SR1:1349" and the glued
        # "SR11349" all resolve to the same reading.
        for room, keywords in self.room_keywords.items():
            for kw in keywords:
                pattern = r'\b' + re.escape(kw.lower()) + r'[\s:\-]*(\d+(?:\.\d+)?)'
                m = re.search(pattern, lower_text)
                if m:
                    seen_rooms[room] = self._to_kwh(float(m.group(1)))
                    break

        # Phase 2: for any room whose keyword appeared but had no number
        # directly after it (e.g. "3069 BR"), fall back to the nearest number.
        numbers = self.extract_numbers(message_text)
        if numbers:
            for room, kw_pos in self.find_room_keywords(message_text):
                if room in seen_rooms:
                    continue
                after = [(v, p) for v, p in numbers if p > kw_pos]
                candidates = after if after else numbers
                nearest = min(candidates, key=lambda x: abs(x[1] - kw_pos))
                seen_rooms[room] = self._to_kwh(nearest[0])

        return list(seen_rooms.items())

    def extract_from_manifest(self, manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)

        readings = {room: None for room in self.rooms}

        for item in manifest.get("items", []):
            if item.get("type") != "text":
                continue
            results = self.parse_message(item["message_text"])
            for room, kwh in results:
                if room in readings:
                    readings[room] = kwh

        return readings


def main():
    try:
        with open("config.json", "r", encoding="utf-8") as f:
            config = json.load(f)

        manifest_path = Path(config["paths"]["raw"]) / "manifest.json"

        if not manifest_path.exists():
            raise FileNotFoundError(f"Manifest not found: {manifest_path}")

        extractor = ReadingExtractor(config)
        readings = extractor.extract_from_manifest(manifest_path)

        missing_rooms = [r for r, v in readings.items() if v is None]

        if missing_rooms:
            print(f"WARNING: No reading found for: {', '.join(missing_rooms)}", file=sys.stderr)
            print("Options: [s]top and add missing readings, [c]ontinue saving nulls", file=sys.stderr)
            choice = input("Choice [s/c]: ").strip().lower()
            if choice != "c":
                print("Stopped. Add the missing readings to the manifest and re-run.", file=sys.stderr)
                sys.exit(1)

        output = {
            "source_manifest": str(manifest_path),
            "extracted_at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S"),
            "readings": readings,
            "missing_rooms": missing_rooms,
        }

        output_path = Path(config["paths"]["parsed"]) / "readings.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2)

        print(f"Readings extracted: {output_path}")
        for room, kwh in readings.items():
            if kwh is not None:
                print(f"  {room}: {kwh} kWh")
            else:
                print(f"  {room}: MISSING")

    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
