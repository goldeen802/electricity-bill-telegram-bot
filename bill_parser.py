import json
import re
from pathlib import Path
from datetime import datetime
import pdfplumber


class BillParser:
    """Extract billing information from electricity bill PDFs."""

    def __init__(self):
        pass

    def parse_number_from_text(self, text):
        """Extract the first numeric value (including decimals) from text."""
        match = re.search(r"\d+(?:\.\d+)?", text)
        if match:
            value = float(match.group())
            return value if "." in match.group() else int(value)
        return None

    def parse_date_range(self, text):
        """
        Extract date range from text like '01 Apr 2026 to 30 Apr 2026'.
        Returns (start_date, end_date) as 'YYYY-MM-DD' strings, or (None, None).
        """
        pattern = r"(\d{1,2})\s+(\w+)\s+(\d{4})\s+to\s+(\d{1,2})\s+(\w+)\s+(\d{4})"
        match = re.search(pattern, text, re.IGNORECASE)

        if match:
            s_day, s_mon, s_yr, e_day, e_mon, e_yr = match.groups()
            start_date = datetime.strptime(f"{s_day} {s_mon} {s_yr}", "%d %b %Y").strftime("%Y-%m-%d")
            end_date = datetime.strptime(f"{e_day} {e_mon} {e_yr}", "%d %b %Y").strftime("%Y-%m-%d")
            return start_date, end_date

        return None, None

    def _parse_dmy_period(self, text):
        """
        Extract TNB billing period from text like 'TEMPOH BIL\n04.04.2026 - 03.05.2026'.
        Returns (start_date, end_date) as 'YYYY-MM-DD' strings, or (None, None).
        """
        match = re.search(r"(\d{2})\.(\d{2})\.(\d{4})\s*-\s*(\d{2})\.(\d{2})\.(\d{4})", text)
        if match:
            s_day, s_mon, s_yr, e_day, e_mon, e_yr = match.groups()
            start = datetime(int(s_yr), int(s_mon), int(s_day)).strftime("%Y-%m-%d")
            end = datetime(int(e_yr), int(e_mon), int(e_day)).strftime("%Y-%m-%d")
            return start, end
        return None, None

    def extract_from_pdf(self, pdf_path):
        """
        Extract bill data from a TNB (Tenaga Nasional Berhad) electricity bill PDF.

        Extracts from Malay-language TNB bills:
        - TEMPOH BIL: billing period in DD.MM.YYYY - DD.MM.YYYY format
        - Jumlah Bil Anda (RM): total amount due this month
        - Jumlah Penggunaan Anda kWh ...: last number in row is total kWh
        - Sila bayar sebelum: payment due date

        If the PDF is scanned (image-based), extraction will fail.
        """
        try:
            with pdfplumber.open(pdf_path) as pdf:
                text = "\n".join(
                    page.extract_text() or "" for page in pdf.pages
                )
        except Exception as e:
            raise ValueError(f"Failed to open PDF {pdf_path}: {e}")

        bill_data = {
            "source_file": str(pdf_path),
            "billing_period_start": None,
            "billing_period_end": None,
            "total_kwh": None,
            "total_amount": None,
            "due_date": None,
            "currency": "MYR"
        }

        # Billing period — "TEMPOH BIL\n04.04.2026 - 03.05.2026"
        period_match = re.search(r"TEMPOH BIL[\s\S]{0,30}?(\d{2}\.\d{2}\.\d{4})\s*-\s*(\d{2}\.\d{2}\.\d{4})", text, re.IGNORECASE)
        if period_match:
            bill_data["billing_period_start"], bill_data["billing_period_end"] = self._parse_dmy_period(period_match.group(0))

        # Total kWh — "Jumlah Penggunaan Anda kWh 600.00 194.00 794.00" — last number is the total
        kwh_match = re.search(r"Jumlah Penggunaan Anda\s+kWh\s+[\d,.]+\s+[\d,.]+\s+([\d,.]+)", text, re.IGNORECASE)
        if kwh_match:
            bill_data["total_kwh"] = int(float(kwh_match.group(1).replace(",", "")))

        # Total amount — "Jumlah Bil Anda (RM)\n340.90"
        amount_match = re.search(r"Jumlah Bil Anda\s*\(RM\)\s*\n?\s*([\d,.]+)", text, re.IGNORECASE)
        if amount_match:
            bill_data["total_amount"] = float(amount_match.group(1).replace(",", ""))

        # Due date — "Sila bayar sebelum\n03 Jun 2026"
        due_match = re.search(r"Sila bayar sebelum\s*\n?\s*(\d{1,2}\s+\w+\s+\d{4})", text, re.IGNORECASE)
        if due_match:
            try:
                bill_data["due_date"] = datetime.strptime(due_match.group(1).strip(), "%d %b %Y").strftime("%Y-%m-%d")
            except ValueError:
                pass

        return bill_data


def main():
    """Run the bill parser standalone."""
    import sys

    try:
        with open("config.json") as f:
            config = json.load(f)

        manifest_path = Path(config["paths"]["raw"]) / "manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"Manifest not found at {manifest_path}")

        with open(manifest_path) as f:
            manifest = json.load(f)

        pdf_items = [item for item in manifest.get("items", []) if item["type"] == "pdf"]
        if not pdf_items:
            raise ValueError("No PDF files found in manifest")

        pdf_path = pdf_items[-1]["file"]
        if not Path(pdf_path).exists():
            raise FileNotFoundError(f"PDF file not found at {pdf_path}")

        parser = BillParser()
        bill_data = parser.extract_from_pdf(pdf_path)

        required = ["billing_period_start", "billing_period_end", "total_kwh", "total_amount"]
        missing = [f for f in required if bill_data[f] is None]
        if missing:
            raise ValueError(
                f"Failed to extract required fields: {', '.join(missing)}\n"
                f"This may indicate a scanned PDF or unexpected bill format.\n"
                f"Extracted data:\n{json.dumps(bill_data, indent=2)}\n"
                f"Adjust the regex patterns in bill_parser.py to match your bill layout."
            )

        output_path = Path(config["paths"]["parsed"]) / "bill.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            json.dump(bill_data, f, indent=2)

        print(f"Bill extracted: {output_path}")
        print(f"  Billing period: {bill_data['billing_period_start']} to {bill_data['billing_period_end']}")
        print(f"  Total kWh: {bill_data['total_kwh']}")
        print(f"  Total amount: {bill_data['currency']} {bill_data['total_amount']}")

    except FileNotFoundError as e:
        print(f"File not found: {e}", file=sys.stderr)
        sys.exit(1)
    except ValueError as e:
        print(f"Extraction error: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
