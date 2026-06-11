"""Generate per-room payment messages from split.json and write messages.json."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def generate_messages(split_data, config):
    """Return one message dict per room with text, amounts, recipients, and house fund."""
    msg_cfg = config["messaging"]
    house_fund = msg_cfg["house_fund_amount"]
    template = msg_cfg["message_template"]
    room_contacts = config.get("room_contacts", {})

    messages = []
    for room, data in split_data["split"].items():
        aircon = data["per_person"]
        total = round(house_fund + aircon, 2)
        text = template.format(house_fund=house_fund, aircon=aircon, total=total)
        messages.append({
            "room": room,
            "recipients": room_contacts.get(room, []),
            "num_people": data["num_people"],
            "aircon_per_person": aircon,
            "house_fund": house_fund,
            "total": total,
            "text": text,
        })

    return messages


def main():
    """Load split.json and config, generate messages, write messages.json."""
    try:
        with open("config.json", encoding="utf-8") as f:
            config = json.load(f)

        split_path = Path(config["paths"]["parsed"]) / "split.json"
        qr_image_path = config["messaging"]["qr_image_path"]

        if not split_path.exists():
            raise FileNotFoundError(
                f"Split data not found: {split_path}. Run excel_writer.py first."
            )
        if not Path(qr_image_path).exists():
            raise FileNotFoundError(
                f"QR image not found: {qr_image_path}. "
                "Place your Maybank QR image at that path."
            )

        with open(split_path, encoding="utf-8") as f:
            split_data = json.load(f)

        messages = generate_messages(split_data, config)

        output = {
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
            "billing_period_start": split_data.get("billing_period_start"),
            "billing_period_end": split_data.get("billing_period_end"),
            "qr_image": qr_image_path,
            "house_fund": config["messaging"]["house_fund_amount"],
            "messages": messages,
        }

        output_path = Path(config["paths"]["output"]) / "messages.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2, ensure_ascii=False)

        print(f"Messages generated: {output_path}")
        print(f"QR image: {qr_image_path}")
        print()
        for msg in messages:
            print(f"--- {msg['room']} ---")
            print(msg["text"])
            summary = (
                f"(RM {msg['house_fund']} house fund"
                f" + RM {msg['aircon_per_person']:.2f} aircon"
                f" = RM {msg['total']:.2f})"
            )
            print(summary)
            print()

    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except (KeyError, ValueError, json.JSONDecodeError) as e:
        print(f"Data error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
