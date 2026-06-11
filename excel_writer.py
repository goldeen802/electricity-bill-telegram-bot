import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import win32com.client
import win32con
import win32gui


def _auto_click_dialogs(stop_event):
    """Background thread: auto-click any VBA MsgBox that appears."""
    while not stop_event.is_set():
        def _visit(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == "#32770":
                for label in ["&Yes", "OK"]:
                    btn = win32gui.FindWindowEx(hwnd, 0, "Button", label)
                    if btn:
                        win32gui.PostMessage(btn, win32con.BM_CLICK, 0, 0)
                        return
        try:
            win32gui.EnumWindows(_visit, None)
        except Exception:
            pass
        time.sleep(0.25)


def run_macro(workbook_path, bill_data, readings, config):
    """
    Fill Summary Sheet inputs, run CalculateACBill macro, return split dict.

    The macro appends a row to 'AC kWh reading', calculates per-room charges,
    and writes results back to Summary Sheet. Two dialog boxes may appear;
    the background thread auto-clicks them.
    """
    excel_cfg = config["excel"]
    sheet_name = excel_cfg["sheet_name"]
    macro_name = excel_cfg["macro_name"]
    input_cells = excel_cfg["input_cells"]
    room_cells = excel_cfg["room_cells"]

    abs_path = str(Path(workbook_path).resolve())

    xl = win32com.client.Dispatch("Excel.Application")
    xl.Visible = True
    xl.DisplayAlerts = False

    stop_event = threading.Event()
    dialog_thread = threading.Thread(target=_auto_click_dialogs, args=(stop_event,), daemon=True)
    dialog_thread.start()

    try:
        wb = xl.Workbooks.Open(abs_path)
        ws = wb.Sheets(sheet_name)

        ws.Range(input_cells["total_bill"]).Value = bill_data["total_amount"]
        ws.Range(input_cells["total_kwh"]).Value = bill_data["total_kwh"]

        for room, cells in room_cells.items():
            reading = readings.get(room)
            if reading is not None:
                ws.Range(cells["reading"]).Value = reading

        xl.Application.Run(macro_name)
        time.sleep(0.5)

        split = {}
        for room, cells in room_cells.items():
            charge = ws.Range(cells["charge"]).Value
            per_person = ws.Range(cells["per_person"]).Value
            num_people = ws.Range(cells["people"]).Value
            split[room] = {
                "total_charge": round(float(charge or 0), 2),
                "per_person": round(float(per_person or 0), 2),
                "num_people": int(num_people or 0),
            }

        wb.Save()
        return split

    finally:
        stop_event.set()
        try:
            wb.Close(False)
        except Exception:
            pass
        xl.Quit()


def main():
    try:
        with open("config.json") as f:
            config = json.load(f)

        bill_path = Path(config["paths"]["parsed"]) / "bill.json"
        readings_path = Path(config["paths"]["parsed"]) / "readings.json"
        workbook_path = config["excel"]["workbook_path"]

        if not bill_path.exists():
            raise FileNotFoundError(f"Bill data not found: {bill_path}. Run bill_parser.py first.")
        if not readings_path.exists():
            raise FileNotFoundError(f"Readings not found: {readings_path}. Run reading_extractor.py first.")
        if not Path(workbook_path).exists():
            raise FileNotFoundError(f"Workbook not found: {workbook_path}")

        with open(bill_path) as f:
            bill_data = json.load(f)
        with open(readings_path) as f:
            readings_doc = json.load(f)

        readings = readings_doc.get("readings", {})

        missing = [f for f in ["total_amount", "total_kwh"] if not bill_data.get(f)]
        if missing:
            raise ValueError(f"bill.json is missing required fields: {', '.join(missing)}")

        print("Running Excel macro...")
        split = run_macro(workbook_path, bill_data, readings, config)

        output = {
            "source_bill": str(bill_path),
            "source_readings": str(readings_path),
            "calculated_at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S"),
            "billing_period_start": bill_data.get("billing_period_start"),
            "billing_period_end": bill_data.get("billing_period_end"),
            "total_amount": bill_data["total_amount"],
            "total_kwh": bill_data["total_kwh"],
            "split": split,
        }

        output_path = Path(config["paths"]["parsed"]) / "split.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            json.dump(output, f, indent=2)

        print(f"Split calculated: {output_path}")
        for room, data in split.items():
            print(f"  {room}: RM {data['total_charge']:.2f} total "
                  f"({data['num_people']} person(s) × RM {data['per_person']:.2f})")

    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
