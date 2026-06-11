import shutil
from datetime import date
from pathlib import Path

import openpyxl
import pytest

from ledger import read_previous_readings, append_cycle


LEDGER_CFG = {
    "reading_sheet": "AC kWh reading",
    "date_col": "A",
    "room_reading_cols": {"Big Room": "B", "Single Room": "C", "Small Room": "D"},
    "ac_usage_col": "E",
    "kwh_col": "F",
    "rate_col": "L",
    "room_charge_cols": {"Big Room": "M", "Single Room": "N", "Small Room": "O"},
    "hf_part_col": "P",
    "bill_col": "Q",
    "total_ac_charge_col": "R",
    "housefund_sheet": "House Fund",
    "hf_out_start_row": 5,
    "hf_out_date_col": 5,
    "hf_out_amount_col": 6,
    "hf_out_remark_col": 7,
    "hf_out_remark": "TNB Bill (HF)",
}


@pytest.fixture
def workbook_copy(tmp_path):
    src = Path("House Fund.xlsm")
    dst = tmp_path / "House Fund.xlsm"
    shutil.copy(src, dst)
    cfg = dict(LEDGER_CFG, workbook_path=str(dst))
    return cfg, dst


def test_read_previous_readings_returns_last_row(workbook_copy):
    cfg, _ = workbook_copy
    prev = read_previous_readings(cfg)
    # Row 91 is the last data row as of 2026-06-12.
    assert prev["Big Room"] == pytest.approx(3448.1)
    assert prev["Single Room"] == pytest.approx(1549.9)
    assert prev["Small Room"] == pytest.approx(3314.9)


def test_append_cycle_writes_new_row_and_hf_out(workbook_copy):
    cfg, dst = workbook_copy
    split = {
        "rate": 0.5,
        "hf_part": 12.5,
        "split": {
            "Big Room": {"usage": 10, "total_charge": 5.0, "per_person": 5.0, "num_people": 1},
            "Single Room": {"usage": 4, "total_charge": 2.0, "per_person": 2.0, "num_people": 1},
            "Small Room": {"usage": 6, "total_charge": 3.0, "per_person": 3.0, "num_people": 1},
        },
    }
    readings = {"Big Room": 3458.1, "Single Room": 1553.9, "Small Room": 3320.9}
    append_cycle(cfg, readings, total_kwh=100, bill_amount=22.5, split=split, when=date(2026, 7, 10))

    wb = openpyxl.load_workbook(dst)
    ws = wb[cfg["reading_sheet"]]
    new_row = 92
    assert ws[f"B{new_row}"].value == pytest.approx(3458.1)
    assert ws[f"F{new_row}"].value == 100
    assert ws[f"Q{new_row}"].value == pytest.approx(22.5)
    assert ws[f"M{new_row}"].value == pytest.approx(5.0)
    assert ws[f"P{new_row}"].value == pytest.approx(12.5)

    hf = wb[cfg["housefund_sheet"]]
    # an OUT row was appended with our amount + remark
    found = False
    for r in range(5, hf.max_row + 1):
        if hf.cell(r, 7).value == "TNB Bill (HF)" and hf.cell(r, 6).value == pytest.approx(12.5):
            found = True
    assert found
