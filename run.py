"""Orchestrate the full electricity bill pipeline."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from bill_parser import BillParser
from reading_extractor import ReadingExtractor
from excel_writer import run_macro
from message_generator import generate_messages
from whatsapp_scraper import run_scraper
from whatsapp_sender import run_sender, validate


def _section(title):
    print(f"\n{'=' * 60}")
    print(f"  {title}")
    print('=' * 60)


def _pause(prompt):
    """Wait for Enter; Ctrl+C exits cleanly."""
    try:
        input(f"\n{prompt}\nPress Enter to continue, or Ctrl+C to stop... ")
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(0)


def _preflight(config):
    """
    Check all required files and config before opening any browser.
    Returns a list of error strings (empty = all clear).
    """
    errors = []

    workbook = config["excel"]["workbook_path"]
    if not Path(workbook).exists():
        errors.append(f"Excel workbook not found: {workbook}")

    qr = config["messaging"]["qr_image_path"]
    if not Path(qr).exists():
        errors.append(f"QR image not found: {qr}")

    for room, numbers in config.get("room_contacts", {}).items():
        for n in numbers:
            if not str(n).isdigit():
                errors.append(
                    f"Placeholder phone number in '{room}': {n}  "
                    "→ Replace with real number in config.json"
                )
                break

    return errors


def main():
    with open("config.json", encoding="utf-8") as f:
        config = json.load(f)

    parsed_dir = Path(config["paths"]["parsed"])
    output_dir = Path(config["paths"]["output"])

    # -------------------------------------------------------------------------
    # Pre-flight: catch config problems before opening any browser
    # -------------------------------------------------------------------------
    errors = _preflight(config)
    if errors:
        print("Cannot start — fix these issues first:\n")
        for e in errors:
            print(f"  • {e}")
        sys.exit(1)

    # -------------------------------------------------------------------------
    # STEP 1 — Scrape WhatsApp group
    # -------------------------------------------------------------------------
    _section("STEP 1 / 6  —  Scrape WhatsApp group")
    print("A browser window will open.")
    print("  • First run: scan the QR code with your phone.")
    print("  • Subsequent runs: already logged in, no action needed.")
    _pause("Ready to open browser?")

    run_scraper(config)

    manifest_path = Path(config["paths"]["raw"]) / "manifest.json"
    _pause(f"Scrape complete. Review {manifest_path} if needed.")

    # -------------------------------------------------------------------------
    # STEP 2 — Parse TNB bill PDF
    # -------------------------------------------------------------------------
    _section("STEP 2 / 6  —  Parse TNB bill PDF")

    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    pdf_items = [i for i in manifest.get("items", []) if i["type"] == "pdf"]
    if not pdf_items:
        print(
            "Error: no PDF found in manifest.\n"
            "Check that the TNB bill was sent in the WhatsApp group.",
            file=sys.stderr,
        )
        sys.exit(1)

    pdf_path = pdf_items[-1]["file"]
    parser = BillParser()
    bill_data = parser.extract_from_pdf(pdf_path)

    required = ["billing_period_start", "billing_period_end", "total_kwh", "total_amount"]
    missing = [field for field in required if bill_data[field] is None]
    if missing:
        print(
            f"Error: could not extract required fields from PDF: {', '.join(missing)}\n"
            "The PDF may be scanned (image-based) or the bill format changed.\n"
            "Adjust the regex patterns in bill_parser.py.",
            file=sys.stderr,
        )
        sys.exit(1)

    bill_path = parsed_dir / "bill.json"
    bill_path.parent.mkdir(parents=True, exist_ok=True)
    with open(bill_path, "w", encoding="utf-8") as f:
        json.dump(bill_data, f, indent=2)

    print(f"  Period : {bill_data['billing_period_start']} → {bill_data['billing_period_end']}")
    print(f"  Total  : MYR {bill_data['total_amount']}")
    print(f"  kWh    : {bill_data['total_kwh']}")

    # -------------------------------------------------------------------------
    # STEP 3 — Extract meter readings
    # -------------------------------------------------------------------------
    _section("STEP 3 / 6  —  Extract meter readings")

    extractor = ReadingExtractor(config)
    readings = extractor.extract_from_manifest(manifest_path)
    missing_rooms = [r for r, v in readings.items() if v is None]

    if missing_rooms:
        print(f"\nWARNING: No reading found for: {', '.join(missing_rooms)}", file=sys.stderr)
        print("This means no WhatsApp message reported a kWh value for that room.", file=sys.stderr)
        try:
            choice = input("  [s]top to fix, [c]ontinue with null values: ").strip().lower()
        except KeyboardInterrupt:
            print("\nStopped.")
            sys.exit(0)
        if choice != "c":
            print(
                "Stopped. Add the missing reading message to the manifest "
                "and re-run.",
                file=sys.stderr,
            )
            sys.exit(1)

    for room, kwh in readings.items():
        status = f"{kwh} kWh" if kwh is not None else "MISSING"
        print(f"  {room}: {status}")

    readings_doc = {
        "source_manifest": str(manifest_path),
        "extracted_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
        "readings": readings,
        "missing_rooms": missing_rooms,
    }
    readings_path = parsed_dir / "readings.json"
    with open(readings_path, "w", encoding="utf-8") as f:
        json.dump(readings_doc, f, indent=2)

    # -------------------------------------------------------------------------
    # STEP 4 — Calculate bill split via Excel macro
    # -------------------------------------------------------------------------
    _section("STEP 4 / 6  —  Calculate bill split via Excel")
    print("Excel will open briefly, run the AC_Calculator macro, then close.")

    workbook_path = config["excel"]["workbook_path"]
    split = run_macro(workbook_path, bill_data, readings, config)

    split_doc = {
        "billing_period_start": bill_data["billing_period_start"],
        "billing_period_end": bill_data["billing_period_end"],
        "total_amount": bill_data["total_amount"],
        "total_kwh": bill_data["total_kwh"],
        "split": split,
    }
    split_path = parsed_dir / "split.json"
    with open(split_path, "w", encoding="utf-8") as f:
        json.dump(split_doc, f, indent=2)

    for room, data in split.items():
        print(
            f"  {room}: RM {data['total_charge']:.2f} total  "
            f"({data['num_people']} person(s) × RM {data['per_person']:.2f})"
        )

    # -------------------------------------------------------------------------
    # STEP 5 — Generate messages
    # -------------------------------------------------------------------------
    _section("STEP 5 / 6  —  Generate payment messages")

    messages = generate_messages(split_doc, config)

    messages_output = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
        "billing_period_start": split_doc.get("billing_period_start"),
        "billing_period_end": split_doc.get("billing_period_end"),
        "qr_image": config["messaging"]["qr_image_path"],
        "house_fund": config["messaging"]["house_fund_amount"],
        "messages": messages,
    }
    messages_path = output_dir / "messages.json"
    messages_path.parent.mkdir(parents=True, exist_ok=True)
    with open(messages_path, "w", encoding="utf-8") as f:
        json.dump(messages_output, f, indent=2, ensure_ascii=False)

    print("\nMessages that will be sent:\n")
    for msg in messages:
        print(f"  ─── {msg['room']} ({msg['num_people']} person(s)) ───")
        print(f"  To : {', '.join(msg['recipients'])}")
        print(f"  Msg: {msg['text']}")
        print()

    _pause("Review the messages above. Continue to send them via WhatsApp?")

    # -------------------------------------------------------------------------
    # STEP 6 — Send WhatsApp messages
    # -------------------------------------------------------------------------
    _section("STEP 6 / 6  —  Send WhatsApp messages")
    print("Browser will open. Watch the messages being sent in real time.")
    print("Close the browser window to abort mid-run.")

    run_sender(config)

    print("\n" + "=" * 60)
    print("  All done.")
    print("=" * 60)


if __name__ == "__main__":
    main()
