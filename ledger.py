"""Read the previous cumulative readings from House Fund.xlsm and append a new
monthly row. Uses openpyxl only — no Excel application, no COM, no dialogs.

Computed columns (E, L, M, N, O, P, R) are written as VALUES so the sheet shows
correct numbers even if opened by something that does not recalc formulas.
"""
from datetime import date

import openpyxl


def _last_data_row(ws, col_letter):
    """Highest row whose cell in col_letter is non-empty (data start = row 3)."""
    last = 2
    for row in range(3, ws.max_row + 1):
        if ws[f"{col_letter}{row}"].value is not None:
            last = row
    return last


def read_previous_readings(cfg):
    """Return {room: cumulative reading} from the last data row of the sheet."""
    wb = openpyxl.load_workbook(cfg["workbook_path"], data_only=True)
    ws = wb[cfg["reading_sheet"]]
    first_room_col = next(iter(cfg["room_reading_cols"].values()))
    last = _last_data_row(ws, first_room_col)
    result = {}
    for room, col in cfg["room_reading_cols"].items():
        result[room] = ws[f"{col}{last}"].value
    wb.close()
    return result


def append_cycle(cfg, readings, total_kwh, bill_amount, split, when=None):
    """Append one row to the reading sheet and one OUT row to House Fund."""
    when = when or date.today()
    wb = openpyxl.load_workbook(cfg["workbook_path"], keep_vba=True)
    ws = wb[cfg["reading_sheet"]]

    first_room_col = next(iter(cfg["room_reading_cols"].values()))
    new_row = _last_data_row(ws, first_room_col) + 1

    ws[f"{cfg['date_col']}{new_row}"].value = when
    ws[f"{cfg['date_col']}{new_row}"].number_format = "dd/mm/yyyy"

    total_usage = 0.0
    for room, col in cfg["room_reading_cols"].items():
        ws[f"{col}{new_row}"].value = readings[room]
        total_usage += split["split"][room]["usage"]

    ws[f"{cfg['ac_usage_col']}{new_row}"].value = total_usage
    ws[f"{cfg['kwh_col']}{new_row}"].value = total_kwh
    ws[f"{cfg['bill_col']}{new_row}"].value = bill_amount
    ws[f"{cfg['rate_col']}{new_row}"].value = split["rate"]
    for room, col in cfg["room_charge_cols"].items():
        ws[f"{col}{new_row}"].value = split["split"][room]["total_charge"]
    ws[f"{cfg['hf_part_col']}{new_row}"].value = split["hf_part"]
    ws[f"{cfg['total_ac_charge_col']}{new_row}"].value = total_usage * split["rate"]

    # House Fund OUT row (date, amount = HF electricity part, remark)
    if split["hf_part"] and split["hf_part"] > 0:
        hf = wb[cfg["housefund_sheet"]]
        out_row = _last_data_row(hf, openpyxl.utils.get_column_letter(cfg["hf_out_date_col"])) + 1
        if out_row < cfg["hf_out_start_row"]:
            out_row = cfg["hf_out_start_row"]
        hf.cell(out_row, cfg["hf_out_date_col"]).value = when
        hf.cell(out_row, cfg["hf_out_date_col"]).number_format = "dd/mm/yyyy"
        hf.cell(out_row, cfg["hf_out_amount_col"]).value = round(split["hf_part"], 2)
        hf.cell(out_row, cfg["hf_out_remark_col"]).value = cfg["hf_out_remark"]

    wb.save(cfg["workbook_path"])
    wb.close()
    return new_row
