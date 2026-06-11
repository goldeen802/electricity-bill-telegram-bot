# Telegram Bill Bot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the two fragile WhatsApp-Web browser-automation steps (scraping readings, sending messages) with a Telegram bot on the official Bot API, while reusing the proven PDF parser and porting the Excel calculation to Python with a parity gate.

**Architecture:** A Telegram bot (`bot.py`, long-polling) is the entry point. Roommates register their room once (`/start`) and submit a cumulative meter reading with `/reading <n>` in a group. The admin forwards the TNB PDF and runs `/preview` then `/send` in DM. The engine reuses `bill_parser.py`, computes the split in a new `calc.py` (flat rate = bill ÷ total kWh), appends a ledger row to `House Fund.xlsm` via `openpyxl` (no Excel app), and DMs each registered person their amount + QR. State lives in `data/registry.json` and `data/cycle.json`.

**Tech Stack:** Python 3.11+, `python-telegram-bot==21.6` (async long-polling), `openpyxl` (ledger), `pdfplumber` (existing parser), Windows Task Scheduler + `pythonw.exe` (hidden auto-start).

---

## File Structure

**Create:**
- `calc.py` — pure-Python split calculation (flat rate). No I/O.
- `ledger.py` — read previous readings from + append a row to `House Fund.xlsm` via openpyxl.
- `store.py` — JSON-backed Registry (user→room) and Cycle (current bill/readings) + headcount resolution.
- `bot.py` — Telegram handlers and `main()` long-polling entry point.
- `setup.bat` — install deps + register hidden auto-start scheduled task.
- `uninstall.bat` — remove the scheduled task.
- `.env.example` — `TELEGRAM_BOT_TOKEN=` placeholder.
- `tests/test_calc.py`, `tests/test_ledger.py`, `tests/test_store.py`

**Modify:**
- `config.json` — drop `room_contacts`; add `admin_user_id`, `telegram`, `room_people`, `ledger`; keep `messaging`, `rooms`.
- `requirements.txt` — add `python-telegram-bot==21.6`, `openpyxl`, `python-dotenv`; drop `playwright`.
- `README.md` — replace run instructions with bot + handoff sections.

**Reuse unchanged:**
- `bill_parser.py` — `BillParser().extract_from_pdf(path)` → dict with `total_kwh`, `total_amount`, period.
- `message_generator.py` — `generate_messages(split_doc, config)` → per-room text (recipients ignored; bot resolves them from the registry).

**Retire (delete in final task):**
- `whatsapp_scraper.py`, `whatsapp_sender.py`, `excel_writer.py`, `reading_extractor.py`, `run.py`, `run.bat`, `send_room.py`, `send_room.bat`, and their tests.

---

## Data shapes (reference — used across tasks)

`data/registry.json`:
```json
{ "users": { "12345678": { "name": "Alice", "room": "Big Room" } } }
```

`data/cycle.json`:
```json
{
  "open": true,
  "opened_at": "2026-06-12T10:00:00",
  "bill": { "total_amount": 520.05, "total_kwh": 1056,
            "billing_period_start": "2026-05-01", "billing_period_end": "2026-05-31" },
  "readings": { "Big Room": { "kwh": 3448.1, "by": "Alice", "at": "2026-06-12T10:05:00" } },
  "people_override": { "Big Room": 3 }
}
```

`compute_split(...)` return value (compatible with `message_generator.generate_messages`):
```json
{
  "rate": 0.4924715909,
  "hf_part": 315.7728,
  "split": {
    "Big Room": { "usage": 157.5, "total_charge": 77.5643, "per_person": 25.8548, "num_people": 3 }
  }
}
```

---

## Task 1: Dependencies, config migration, and `.env`

**Files:**
- Modify: `requirements.txt`
- Modify: `config.json`
- Create: `.env.example`
- Modify: `.gitignore`

- [ ] **Step 1: Update `requirements.txt`**

Replace the entire file with:

```
pdfplumber==0.10.3
openpyxl==3.1.5
python-telegram-bot==21.6
python-dotenv==1.0.1
```

(Drop `playwright` and `pywin32` — no browser, no COM.)

- [ ] **Step 2: Install dependencies**

Run: `pip install -r requirements.txt`
Expected: installs without error; `python -c "import telegram, openpyxl, dotenv"` prints nothing and exits 0.

- [ ] **Step 3: Create `.env.example`**

```
# Create your bot with @BotFather in Telegram, then paste the token here and
# save this file as ".env" (without the .example).
TELEGRAM_BOT_TOKEN=123456:ABC-your-token-here
```

- [ ] **Step 4: Ensure `.env` and state files are git-ignored**

Add these lines to `.gitignore` if not already present:

```
.env
data/registry.json
data/cycle.json
```

- [ ] **Step 5: Migrate `config.json`**

Replace the whole file with this (keeps `rooms` + `messaging`; removes `room_contacts`, `room_keywords`, `paths.raw`, and the `excel` macro/COM block; adds `admin_user_id`, `telegram`, `room_people`, `ledger`):

```json
{
  "rooms": ["Big Room", "Single Room", "Small Room"],
  "admin_user_id": 0,
  "telegram": {
    "group_chat_id": 0,
    "reading_prompt": "Reply with your room's current meter reading (a number, e.g. 3448.1)."
  },
  "room_people": { "Big Room": 3, "Single Room": 1, "Small Room": 3 },
  "paths": { "parsed": "data/parsed", "output": "data/output" },
  "ledger": {
    "workbook_path": "House Fund.xlsm",
    "reading_sheet": "AC kWh reading",
    "date_col": "A",
    "room_reading_cols": { "Big Room": "B", "Single Room": "C", "Small Room": "D" },
    "ac_usage_col": "E",
    "kwh_col": "F",
    "rate_col": "L",
    "room_charge_cols": { "Big Room": "M", "Single Room": "N", "Small Room": "O" },
    "hf_part_col": "P",
    "bill_col": "Q",
    "total_ac_charge_col": "R",
    "housefund_sheet": "House Fund",
    "hf_out_start_row": 5,
    "hf_out_date_col": 5,
    "hf_out_amount_col": 6,
    "hf_out_remark_col": 7,
    "hf_out_remark": "TNB Bill (HF)"
  },
  "messaging": {
    "house_fund_amount": 50,
    "qr_image_path": "assets/maybank_qr.jpeg",
    "message_template": "Hi brother, can pay this month house fund to the QR code above. The amount you need to pay is {house_fund}(this month house fund) + {aircon:.2f} (aircon) = {total:.2f}. Can screenshot to me the receipt after the payment, thanks!"
  }
}
```

- [ ] **Step 6: Commit**

```bash
git add requirements.txt config.json .env.example .gitignore
git commit -m "chore: telegram-bot deps and config migration"
```

---

## Task 2: `calc.py` — split calculation with parity gate

This is the money logic and the highest-risk port. Build it test-first against the Excel-cached ground-truth values for rows 89/90/91 of `House Fund.xlsm`.

**Files:**
- Create: `calc.py`
- Test: `tests/test_calc.py`

- [ ] **Step 1: Write the failing parity test**

`tests/test_calc.py`:

```python
import pytest
from calc import compute_split

# Ground truth captured from House Fund.xlsm (data_only=True) on 2026-06-12.
# Each case: previous cumulative readings, current cumulative readings,
# bill amount (Q), total kWh (F), and Excel's computed rate (L) + charges (M/N/O) + HF part (P).
CASES = [
    {  # row 89 (prev = row 88)
        "prev": {"Big Room": 2879.6, "Single Room": 1196.6, "Small Room": 2767.9},
        "curr": {"Big Room": 3069.7, "Single Room": 1290.3, "Small Room": 2960.2},
        "bill": 472.2, "kwh": 1035,
        "rate": 0.456231884057971,
        "charge": {"Big Room": 86.72968115942024, "Single Room": 42.7489275362319, "Small Room": 87.73339130434769},
        "hf_part": 254.98800000000014,
    },
    {  # row 90 (prev = row 89)
        "prev": {"Big Room": 3069.7, "Single Room": 1290.3, "Small Room": 2960.2},
        "curr": {"Big Room": 3290.6, "Single Room": 1419.6, "Small Room": 3187.9},
        "bill": 340.9, "kwh": 794,
        "rate": 0.42934508816120903,
        "charge": {"Big Room": 94.84232997481111, "Single Room": 55.514319899244306, "Small Room": 97.76187657430741},
        "hf_part": 92.78147355163713,
    },
    {  # row 91 (prev = row 90)
        "prev": {"Big Room": 3290.6, "Single Room": 1419.6, "Small Room": 3187.9},
        "curr": {"Big Room": 3448.1, "Single Room": 1549.9, "Small Room": 3314.9},
        "bill": 520.05, "kwh": 1056,
        "rate": 0.4924715909090909,
        "charge": {"Big Room": 77.56427556818181, "Single Room": 64.16904829545463, "Small Room": 62.54389204545454},
        "hf_part": 315.772784090909,
    },
]

PEOPLE = {"Big Room": 3, "Single Room": 1, "Small Room": 3}


@pytest.mark.parametrize("case", CASES)
def test_parity_with_excel(case):
    result = compute_split(case["bill"], case["kwh"], case["curr"], case["prev"], PEOPLE)
    assert result["rate"] == pytest.approx(case["rate"], rel=1e-9)
    for room, expected_charge in case["charge"].items():
        assert result["split"][room]["total_charge"] == pytest.approx(expected_charge, abs=1e-6)
    assert result["hf_part"] == pytest.approx(case["hf_part"], abs=1e-6)


def test_per_person_row91():
    case = CASES[-1]
    result = compute_split(case["bill"], case["kwh"], case["curr"], case["prev"], PEOPLE)
    # Excel Summary C10 = 25.85475852272727 for Big Room (3 people)
    assert result["split"]["Big Room"]["per_person"] == pytest.approx(25.85475852272727, abs=1e-6)
    assert result["split"]["Big Room"]["num_people"] == 3


def test_zero_people_does_not_crash():
    result = compute_split(100.0, 200, {"Big Room": 10}, {"Big Room": 0}, {"Big Room": 0})
    assert result["split"]["Big Room"]["per_person"] == 0
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_calc.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'calc'`.

- [ ] **Step 3: Implement `calc.py`**

```python
"""Pure-Python electricity split: flat rate = bill amount / total kWh.

Mirrors the live formula on the 'AC kWh reading' sheet of House Fund.xlsm:
  rate                = bill_amount / total_kwh
  room usage          = current_cumulative - previous_cumulative
  room charge         = usage * rate
  per person          = room charge / headcount
  house-fund part (P) = bill_amount - sum(room charges)
No tiered tariff — the old block columns are vestigial.
"""


def compute_split(bill_amount, total_kwh, current_readings, previous_readings, people):
    """Return the per-room split plus the rate and house-fund remainder.

    current_readings / previous_readings: {room: cumulative meter value}
    people: {room: headcount}
    """
    rate = bill_amount / total_kwh if total_kwh else 0.0

    split = {}
    charges_sum = 0.0
    for room, current in current_readings.items():
        previous = previous_readings.get(room, current)
        usage = current - previous
        charge = usage * rate
        charges_sum += charge
        headcount = int(people.get(room, 0) or 0)
        per_person = charge / headcount if headcount > 0 else 0
        split[room] = {
            "usage": usage,
            "total_charge": charge,
            "per_person": per_person,
            "num_people": headcount,
        }

    return {
        "rate": rate,
        "hf_part": bill_amount - charges_sum,
        "split": split,
    }
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_calc.py -v`
Expected: PASS (5 tests: 3 parametrized parity + per-person + zero-people).

- [ ] **Step 5: Commit**

```bash
git add calc.py tests/test_calc.py
git commit -m "feat: add calc.py split with Excel parity gate"
```

---

## Task 3: `ledger.py` — read previous readings + append to workbook

**Files:**
- Create: `ledger.py`
- Test: `tests/test_ledger.py`

- [ ] **Step 1: Write the failing test**

`tests/test_ledger.py`:

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_ledger.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ledger'`.

- [ ] **Step 3: Implement `ledger.py`**

```python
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
        hf.cell(out_row, cfg["hf_out_amount_col"]).value = split["hf_part"]
        hf.cell(out_row, cfg["hf_out_remark_col"]).value = cfg["hf_out_remark"]

    wb.save(cfg["workbook_path"])
    wb.close()
    return new_row
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_ledger.py -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add ledger.py tests/test_ledger.py
git commit -m "feat: add ledger.py openpyxl read/append (no COM)"
```

---

## Task 4: `store.py` — registry, cycle state, headcount resolution

**Files:**
- Create: `store.py`
- Test: `tests/test_store.py`

- [ ] **Step 1: Write the failing test**

`tests/test_store.py`:

```python
from pathlib import Path

from store import Store


def make_store(tmp_path):
    return Store(
        registry_path=tmp_path / "registry.json",
        cycle_path=tmp_path / "cycle.json",
        rooms=["Big Room", "Single Room", "Small Room"],
        room_people_default={"Big Room": 3, "Single Room": 1, "Small Room": 3},
    )


def test_register_and_lookup(tmp_path):
    s = make_store(tmp_path)
    s.register(111, "Alice", "Big Room")
    s.register(222, "Bob", "Big Room")
    assert s.room_of(111) == "Big Room"
    assert sorted(u["name"] for u in s.users_in_room("Big Room")) == ["Alice", "Bob"]
    # persisted across instances
    s2 = make_store(tmp_path)
    assert s2.room_of(222) == "Big Room"


def test_headcount_priority_override_then_registered_then_default(tmp_path):
    s = make_store(tmp_path)
    # default when nobody registered and no override
    assert s.headcount("Small Room") == (3, "config default")
    # registered count wins over default
    s.register(1, "A", "Small Room")
    s.register(2, "B", "Small Room")
    assert s.headcount("Small Room") == (2, "registrations")
    # override wins over everything
    s.set_people_override("Small Room", 5)
    assert s.headcount("Small Room") == (5, "admin override")


def test_cycle_open_record_close(tmp_path):
    s = make_store(tmp_path)
    s.open_cycle()
    s.set_bill({"total_amount": 520.05, "total_kwh": 1056})
    s.record_reading("Big Room", 3448.1, "Alice")
    c = s.cycle()
    assert c["open"] is True
    assert c["bill"]["total_kwh"] == 1056
    assert c["readings"]["Big Room"]["kwh"] == 3448.1
    assert s.missing_rooms() == ["Single Room", "Small Room"]
    s.close_cycle()
    assert s.cycle()["open"] is False
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_store.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'store'`.

- [ ] **Step 3: Implement `store.py`**

```python
"""JSON-backed persistence for the Telegram bill bot.

Two files:
  registry.json  — Telegram user id -> {name, room}
  cycle.json     — the current billing cycle (bill, readings, people override)

Headcount resolution order: admin override > registered count > config default.
"""
import json
from datetime import datetime, timezone
from pathlib import Path


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _load(path, default):
    p = Path(path)
    if not p.exists():
        return dict(default)
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _save(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


class Store:
    def __init__(self, registry_path, cycle_path, rooms, room_people_default):
        self.registry_path = registry_path
        self.cycle_path = cycle_path
        self.rooms = rooms
        self.room_people_default = room_people_default
        self._registry = _load(registry_path, {"users": {}})
        self._cycle = _load(cycle_path, {"open": False, "readings": {}})

    # ---- registry ----
    def register(self, user_id, name, room):
        self._registry["users"][str(user_id)] = {"name": name, "room": room}
        _save(self.registry_path, self._registry)

    def room_of(self, user_id):
        u = self._registry["users"].get(str(user_id))
        return u["room"] if u else None

    def users_in_room(self, room):
        return [
            {"id": int(uid), "name": u["name"]}
            for uid, u in self._registry["users"].items()
            if u["room"] == room
        ]

    def registered_count(self, room):
        return len(self.users_in_room(room))

    def headcount(self, room):
        """Return (count, source_label)."""
        override = self._cycle.get("people_override", {}).get(room)
        if override is not None:
            return int(override), "admin override"
        registered = self.registered_count(room)
        if registered > 0:
            return registered, "registrations"
        return int(self.room_people_default.get(room, 0)), "config default"

    def people_map(self):
        return {room: self.headcount(room)[0] for room in self.rooms}

    # ---- cycle ----
    def cycle(self):
        return self._cycle

    def open_cycle(self):
        self._cycle = {"open": True, "opened_at": _now(), "readings": {}, "people_override": {}}
        _save(self.cycle_path, self._cycle)

    def close_cycle(self):
        self._cycle["open"] = False
        _save(self.cycle_path, self._cycle)

    def set_bill(self, bill):
        self._cycle["bill"] = bill
        _save(self.cycle_path, self._cycle)

    def record_reading(self, room, kwh, by):
        self._cycle.setdefault("readings", {})[room] = {"kwh": kwh, "by": by, "at": _now()}
        _save(self.cycle_path, self._cycle)

    def set_people_override(self, room, count):
        self._cycle.setdefault("people_override", {})[room] = int(count)
        _save(self.cycle_path, self._cycle)

    def missing_rooms(self):
        have = set(self._cycle.get("readings", {}).keys())
        return [r for r in self.rooms if r not in have]
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_store.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add store.py tests/test_store.py
git commit -m "feat: add store.py registry/cycle/headcount"
```

---

## Task 5: `bot.py` — config loading, auth helpers, and registration flow

**Files:**
- Create: `bot.py`

- [ ] **Step 1: Create `bot.py` with config/store bootstrap and registration handlers**

```python
"""Telegram bill bot — long-polling entry point.

Run: python bot.py   (or pythonw bot.py for hidden auto-start)
Roommates: /start -> pick room -> /reading <number> in the group.
Admin (DM): /newbill, forward the TNB PDF, /status, /setpeople, /preview, /send.
"""
import json
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from store import Store

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("billbot")

CONFIG = json.loads(Path("config.json").read_text(encoding="utf-8"))
STORE = Store(
    registry_path=Path("data/registry.json"),
    cycle_path=Path("data/cycle.json"),
    rooms=CONFIG["rooms"],
    room_people_default=CONFIG["room_people"],
)


def is_admin(user_id):
    return user_id == CONFIG["admin_user_id"]


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    buttons = [
        [InlineKeyboardButton(room, callback_data=f"room:{room}")]
        for room in CONFIG["rooms"]
    ]
    await update.message.reply_text(
        "Welcome! Tap the room you live in so I know who to bill and where to "
        "send your share:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def on_room_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    room = query.data.split(":", 1)[1]
    user = query.from_user
    STORE.register(user.id, user.full_name, room)
    await query.edit_message_text(
        f"Got it, {user.full_name} — you're registered to *{room}*.\n"
        f"Each month, send your meter reading here or in the group with "
        f"`/reading <number>`.",
        parse_mode="Markdown",
    )


def build_application():
    load_dotenv()
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CallbackQueryHandler(on_room_chosen, pattern=r"^room:"))
    return app


def main():
    app = build_application()
    log.info("Bill bot starting (long polling).")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Verify it imports and constructs without a token**

Run: `python -c "import bot; print('ok')"`
Expected: prints `ok` (module imports; `main()` not called, so no token needed).

- [ ] **Step 3: Commit**

```bash
git add bot.py
git commit -m "feat: bot.py bootstrap + registration flow"
```

---

## Task 6: Reading collection — `/reading`, `/newbill`, `/status`

**Files:**
- Modify: `bot.py`

- [ ] **Step 1: Add reading + cycle commands to `bot.py`**

Add these handler functions after `on_room_chosen`:

```python
async def cmd_newbill(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    STORE.open_cycle()
    await update.message.reply_text(
        "New billing cycle opened. Now forward me the TNB bill PDF, and tell "
        "roommates to send `/reading <number>`."
    )
    group_id = CONFIG["telegram"].get("group_chat_id")
    if group_id:
        await context.bot.send_message(
            chat_id=group_id,
            text="📢 New electricity bill cycle is open!\n"
            + CONFIG["telegram"]["reading_prompt"]
            + "\nSubmit with: /reading <number>",
        )


async def cmd_reading(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    room = STORE.room_of(user.id)
    if room is None:
        await update.message.reply_text(
            "I don't know your room yet. DM me /start first to register."
        )
        return
    if not context.args:
        await update.message.reply_text("Usage: /reading 3448.1")
        return
    try:
        value = float(context.args[0])
    except ValueError:
        await update.message.reply_text("That doesn't look like a number. Example: /reading 3448.1")
        return
    if not STORE.cycle().get("open"):
        await update.message.reply_text("No billing cycle is open yet — ask the admin to /newbill.")
        return
    STORE.record_reading(room, value, user.full_name)
    await update.message.reply_text(f"✅ {room}: {value} kWh recorded ({user.full_name}).")


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    cycle = STORE.cycle()
    if not cycle.get("open"):
        await update.message.reply_text("No open cycle. Use /newbill to start one.")
        return
    lines = ["*Cycle status*"]
    bill = cycle.get("bill")
    lines.append(f"Bill: RM {bill['total_amount']} / {bill['total_kwh']} kWh" if bill else "Bill: ⏳ not received")
    for room in CONFIG["rooms"]:
        r = cycle.get("readings", {}).get(room)
        count, source = STORE.headcount(room)
        reading = f"{r['kwh']} kWh ({r['by']})" if r else "❌ missing"
        lines.append(f"• {room}: {reading} — {count} people ({source})")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
```

- [ ] **Step 2: Register the new handlers in `build_application`**

In `build_application`, add before `return app`:

```python
    app.add_handler(CommandHandler("newbill", cmd_newbill))
    app.add_handler(CommandHandler("reading", cmd_reading))
    app.add_handler(CommandHandler("status", cmd_status))
```

- [ ] **Step 3: Verify import still succeeds**

Run: `python -c "import bot; print('ok')"`
Expected: prints `ok`.

- [ ] **Step 4: Commit**

```bash
git add bot.py
git commit -m "feat: reading collection commands (/newbill /reading /status)"
```

---

## Task 7: Bill PDF intake — reuse `bill_parser`

**Files:**
- Modify: `bot.py`

- [ ] **Step 1: Add a document handler that parses a forwarded PDF**

Add this handler to `bot.py`:

```python
from bill_parser import BillParser


async def on_pdf(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    doc = update.message.document
    if not doc or not doc.file_name.lower().endswith(".pdf"):
        return
    if not STORE.cycle().get("open"):
        await update.message.reply_text("Open a cycle first with /newbill, then send the PDF.")
        return

    parsed_dir = Path(CONFIG["paths"]["parsed"])
    parsed_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = parsed_dir / "bill.pdf"
    tg_file = await doc.get_file()
    await tg_file.download_to_drive(str(pdf_path))

    bill = BillParser().extract_from_pdf(str(pdf_path))
    missing = [f for f in ("total_kwh", "total_amount") if bill.get(f) is None]
    if missing:
        await update.message.reply_text(
            "I couldn't read these fields from the PDF: "
            + ", ".join(missing)
            + ".\nIt may be a scanned image. You can set them manually later."
        )
        return
    STORE.set_bill(bill)
    await update.message.reply_text(
        f"📄 Bill read: RM {bill['total_amount']} for {bill['total_kwh']} kWh "
        f"({bill.get('billing_period_start')} → {bill.get('billing_period_end')})."
    )
```

- [ ] **Step 2: Register the document handler in `build_application`**

Add before `return app`:

```python
    app.add_handler(MessageHandler(filters.Document.PDF, on_pdf))
```

- [ ] **Step 3: Verify import still succeeds**

Run: `python -c "import bot; print('ok')"`
Expected: prints `ok`.

- [ ] **Step 4: Commit**

```bash
git add bot.py
git commit -m "feat: parse forwarded TNB PDF via bill_parser"
```

---

## Task 8: Admin calc/preview/send + `/setpeople`

**Files:**
- Modify: `bot.py`

- [ ] **Step 1: Add a helper that assembles the split for the current cycle**

Add to `bot.py`:

```python
from datetime import date

from calc import compute_split
from ledger import read_previous_readings, append_cycle
from message_generator import generate_messages


def _current_split():
    """Build the split from cycle state. Returns (split_doc, error_str)."""
    cycle = STORE.cycle()
    if not cycle.get("open"):
        return None, "No open cycle. Use /newbill."
    bill = cycle.get("bill")
    if not bill:
        return None, "No bill yet — forward me the TNB PDF."
    missing = STORE.missing_rooms()
    if missing:
        return None, "Missing readings for: " + ", ".join(missing)

    current = {room: cycle["readings"][room]["kwh"] for room in CONFIG["rooms"]}
    previous = read_previous_readings(dict(CONFIG["ledger"]))
    people = STORE.people_map()
    split = compute_split(bill["total_amount"], bill["total_kwh"], current, previous, people)

    split_doc = {
        "billing_period_start": bill.get("billing_period_start"),
        "billing_period_end": bill.get("billing_period_end"),
        "total_amount": bill["total_amount"],
        "total_kwh": bill["total_kwh"],
        "split": split["split"],
        "_rate": split["rate"],
        "_hf_part": split["hf_part"],
        "_current_readings": current,
    }
    return split_doc, None
```

- [ ] **Step 2: Add `/setpeople`, `/preview`, and `/send` handlers**

```python
async def cmd_setpeople(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    # Usage: /setpeople Big Room 3   (room may contain spaces; last token is count)
    if len(context.args) < 2:
        await update.message.reply_text("Usage: /setpeople <Room Name> <count>")
        return
    count = context.args[-1]
    room = " ".join(context.args[:-1])
    if room not in CONFIG["rooms"]:
        await update.message.reply_text(f"Unknown room '{room}'. Rooms: {', '.join(CONFIG['rooms'])}")
        return
    STORE.set_people_override(room, int(count))
    await update.message.reply_text(f"Set {room} headcount to {count} for this cycle.")


async def cmd_preview(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    split_doc, err = _current_split()
    if err:
        await update.message.reply_text("⚠️ " + err)
        return
    msgs = generate_messages(split_doc, CONFIG)
    lines = [
        f"*Preview* — rate RM {split_doc['_rate']:.4f}/kWh, "
        f"house-fund electricity part RM {split_doc['_hf_part']:.2f}",
        "",
    ]
    for m in msgs:
        recipients = [u["name"] for u in STORE.users_in_room(m["room"])]
        count, source = STORE.headcount(m["room"])
        lines.append(f"*{m['room']}* — {count} people ({source}); will DM: "
                     f"{', '.join(recipients) or '⚠️ nobody registered'}")
        lines.append(m["text"])
        lines.append("")
    lines.append("If correct, run /send.")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    split_doc, err = _current_split()
    if err:
        await update.message.reply_text("⚠️ " + err)
        return
    msgs = {m["room"]: m for m in generate_messages(split_doc, CONFIG)}
    qr_path = CONFIG["messaging"]["qr_image_path"]
    sent, failed = [], []
    for room in CONFIG["rooms"]:
        text = msgs[room]["text"]
        for user in STORE.users_in_room(room):
            try:
                with open(qr_path, "rb") as photo:
                    await context.bot.send_photo(chat_id=user["id"], photo=photo, caption=text)
                sent.append(user["name"])
            except Exception as e:  # never aborts the rest of the run
                log.warning("send to %s failed: %s", user["name"], e)
                failed.append(f"{user['name']} ({room})")

    # Persist to the Excel ledger and close the cycle.
    split_for_ledger = {"rate": split_doc["_rate"], "hf_part": split_doc["_hf_part"], "split": split_doc["split"]}
    append_cycle(
        dict(CONFIG["ledger"]),
        readings=split_doc["_current_readings"],
        total_kwh=split_doc["total_kwh"],
        bill_amount=split_doc["total_amount"],
        split=split_for_ledger,
        when=date.today(),
    )
    STORE.close_cycle()

    report = [f"✅ Sent to {len(sent)} people; ledger updated; cycle closed."]
    if failed:
        report.append("⚠️ Could not reach (ask them to /start): " + ", ".join(failed))
    await update.message.reply_text("\n".join(report))
```

- [ ] **Step 3: Register the handlers in `build_application`**

Add before `return app`:

```python
    app.add_handler(CommandHandler("setpeople", cmd_setpeople))
    app.add_handler(CommandHandler("preview", cmd_preview))
    app.add_handler(CommandHandler("send", cmd_send))
```

- [ ] **Step 4: Verify import still succeeds**

Run: `python -c "import bot; print('ok')"`
Expected: prints `ok`.

- [ ] **Step 5: Commit**

```bash
git add bot.py
git commit -m "feat: admin preview/send + setpeople + ledger write on send"
```

---

## Task 9: Live smoke test against a real bot

This verifies the wiring end-to-end. Requires a phone with Telegram. Use a **copy** of the workbook so a mistake never touches the real ledger.

- [ ] **Step 1: Create the bot and capture IDs**

1. In Telegram, message **@BotFather** → `/newbot` → copy the token.
2. Copy `.env.example` to `.env` and paste the token.
3. Message **@userinfobot** to get *your* numeric user id. Put it in `config.json` as `admin_user_id`.
4. Create a Telegram group, add your bot, and (temporarily) add **@RawDataBot** to read the group's `chat.id` (a negative number). Put it in `config.json` as `telegram.group_chat_id`, then remove @RawDataBot.

- [ ] **Step 2: Point the ledger at a copy for the smoke test**

Run: `copy "House Fund.xlsm" "House Fund.smoke.xlsm"`
Then temporarily set `config.json` → `ledger.workbook_path` to `House Fund.smoke.xlsm`.

- [ ] **Step 3: Start the bot**

Run: `python bot.py`
Expected: log line `Bill bot starting (long polling).` and no errors.

- [ ] **Step 4: Walk the full flow from your phone**

1. DM the bot `/start`, tap a room → expect the confirmation.
2. DM `/newbill` → expect cycle-opened reply (and the group prompt).
3. Forward a real TNB PDF → expect `📄 Bill read: RM ... for ... kWh`.
4. In the group, `/reading 9999` for each of the three rooms (register a couple of test accounts or reuse yourself by editing `registry.json`).
5. DM `/status` → expect all rooms present with headcounts + source labels.
6. DM `/preview` → expect the rate line and one message block per room.
7. DM `/send` → expect the QR photo + caption to arrive in DM, then `✅ Sent...` and `cycle closed`.

Expected: `data/cycle.json` shows `"open": false`; `House Fund.smoke.xlsm` has a new row 92 with the readings and computed charges.

- [ ] **Step 5: Restore the real workbook path and clean up**

Set `config.json` → `ledger.workbook_path` back to `House Fund.xlsm`. Delete `House Fund.smoke.xlsm`.

- [ ] **Step 6: Commit config (without secrets)**

```bash
git add config.json
git commit -m "chore: set admin_user_id and group_chat_id"
```

---

## Task 10: Hidden auto-start packaging (`setup.bat` / `uninstall.bat`)

**Files:**
- Create: `setup.bat`
- Create: `uninstall.bat`

- [ ] **Step 1: Create `setup.bat`**

```bat
@echo off
REM One-time setup: install dependencies and register a hidden auto-start task.
REM Run this once. The bot then launches automatically at login, with no window.

echo Installing Python dependencies...
pip install -r requirements.txt
if errorlevel 1 goto :error

REM pythonw.exe runs WITHOUT a console window. Below-normal priority so it never
REM competes with meeting apps. Working dir is fixed to this folder.
set "BOTDIR=%~dp0"
set "PYW=pythonw.exe"

echo Registering scheduled task "TelegramBillBot" (runs at logon, hidden)...
schtasks /Create /TN "TelegramBillBot" /SC ONLOGON /RL LIMITED /F ^
  /TR "cmd /c cd /d \"%BOTDIR%\" && start \"\" /B /BELOWNORMAL %PYW% bot.py"
if errorlevel 1 goto :error

echo.
echo Done. Starting the bot now as well...
cd /d "%BOTDIR%"
start "" /B /BELOWNORMAL %PYW% bot.py
echo The bot is running hidden and will auto-start at every login.
goto :eof

:error
echo Setup failed. Fix the error above and re-run setup.bat.
exit /b 1
```

- [ ] **Step 2: Create `uninstall.bat`**

```bat
@echo off
REM Remove the auto-start task and stop the running bot.
schtasks /Delete /TN "TelegramBillBot" /F
taskkill /IM pythonw.exe /F >nul 2>&1
echo Removed auto-start task and stopped the bot.
```

- [ ] **Step 3: Verify the task registers and the bot runs hidden**

Run: `setup.bat`
Expected: `SUCCESS: The scheduled task "TelegramBillBot" has...`; then `tasklist /FI "IMAGENAME eq pythonw.exe"` lists a `pythonw.exe`; no console window appears.

- [ ] **Step 4: Verify removal**

Run: `uninstall.bat`
Expected: `SUCCESS: The scheduled task "TelegramBillBot" was deleted` and no `pythonw.exe` remains.

- [ ] **Step 5: Re-run setup so the bot is live again**

Run: `setup.bat`
Expected: bot running hidden.

- [ ] **Step 6: Commit**

```bash
git add setup.bat uninstall.bat
git commit -m "feat: hidden auto-start via Task Scheduler + pythonw"
```

---

## Task 11: Retire WhatsApp/Excel-COM modules and old entry points

**Files:**
- Delete: `whatsapp_scraper.py`, `whatsapp_sender.py`, `excel_writer.py`, `reading_extractor.py`, `run.py`, `run.bat`, `send_room.py`, `send_room.bat`
- Delete: `tests/test_whatsapp_scraper.py`, `tests/test_whatsapp_sender.py`, `tests/test_excel_writer.py`, `tests/test_reading_extractor.py`
- Delete (docs): `01-whatsapp-scraper.md`

- [ ] **Step 1: Confirm nothing still imports the doomed modules**

Run: `grep -rEn "whatsapp_scraper|whatsapp_sender|excel_writer|reading_extractor" --include=*.py .`
Expected: only matches inside the files about to be deleted (no references from `bot.py`, `calc.py`, `ledger.py`, `store.py`).

- [ ] **Step 2: Delete the retired files**

Run:
```bash
git rm whatsapp_scraper.py whatsapp_sender.py excel_writer.py reading_extractor.py run.py run.bat send_room.py send_room.bat
git rm tests/test_whatsapp_scraper.py tests/test_whatsapp_sender.py tests/test_excel_writer.py tests/test_reading_extractor.py
git rm 01-whatsapp-scraper.md
```

- [ ] **Step 3: Run the full test suite**

Run: `pytest -v`
Expected: PASS — `tests/test_calc.py`, `tests/test_ledger.py`, `tests/test_store.py`, and the retained `tests/test_bill_parser.py`, `tests/test_message_generator.py`. No collection errors from deleted modules.

- [ ] **Step 4: Commit**

```bash
git add -A
git commit -m "chore: retire WhatsApp scraper/sender and Excel-COM writer"
```

---

## Task 12: Documentation handoff for a non-technical successor

**Files:**
- Modify: `README.md`
- Modify: `00-overview.md`

- [ ] **Step 1: Rewrite `README.md` for the new workflow**

Replace the contents with plain-language operating + handoff instructions:

```markdown
# Electricity Bill Bot (Telegram)

Splits the shared TNB electricity bill among rooms and sends each person their
share on Telegram. No WhatsApp, no manual sending.

## Monthly routine (all from your phone)

1. DM the bot `/newbill`.
2. Forward the TNB bill PDF to the bot.
3. Wait for roommates to send `/reading <meter number>` in the group.
   Check progress anytime with `/status`.
4. DM `/preview` to see everyone's amount.
5. DM `/send`. Each person gets their amount + the payment QR. Done.

The bot also writes the month into `House Fund.xlsm` so you can open it and
check the history anytime.

## Headcount (people per room)

`/preview` and `/status` show how many people each room is split between and
where that number came from:
- "registrations" — how many people tapped /start for that room (automatic).
- "admin override" — you set it this month with `/setpeople Big Room 3`.
- "config default" — the fallback in `config.json` under `room_people`.

To change a room's people count for one month: `/setpeople <Room> <number>`.

## Handing this over to the next person

1. Install Python 3.11+ from python.org (tick "Add to PATH").
2. In Telegram, message **@BotFather**, send `/newbot`, copy the token.
3. Copy `.env.example` to `.env` and paste the token after `TELEGRAM_BOT_TOKEN=`.
4. Message **@userinfobot** to get your numeric id; put it in `config.json` as
   `admin_user_id`.
5. Create a group, add the bot, and set `telegram.group_chat_id` in
   `config.json` (ask the previous person, or use @RawDataBot once to read it).
6. Double-click `setup.bat` once. The bot now runs hidden and starts itself
   every time you log in. To remove it later, run `uninstall.bat`.

Everyone re-registers by DMing the bot `/start` and tapping their room.

## Files

- `bot.py` — the bot (run automatically; you never start it by hand).
- `calc.py` — the split math (bill ÷ kWh × your usage).
- `ledger.py` — writes the month into `House Fund.xlsm`.
- `store.py` — remembers who is in which room and the current cycle.
- `bill_parser.py` — reads the TNB PDF.
- `House Fund.xlsm` — your running ledger.
```

- [ ] **Step 2: Update `00-overview.md` data-flow to reflect the bot**

Replace the "Data flow" and "Tech stack" sections so they describe: Telegram bot (input via `/reading`, PDF forward) → `bill_parser` + `store` → `calc.py` → `ledger.py` (openpyxl) + DM send. Remove all WhatsApp/Playwright/COM references. (Keep the file's "files as interfaces" principle.)

- [ ] **Step 3: Verify the suite is still green and docs have no stale references**

Run: `pytest -q`
Expected: all tests pass.
Run: `grep -rEn "playwright|whatsapp|win32com|xlwings" --include=*.md .`
Expected: no matches (or only inside `docs/superpowers/specs/` historical notes).

- [ ] **Step 4: Commit**

```bash
git add README.md 00-overview.md
git commit -m "docs: rewrite README + overview for Telegram bot workflow"
```

---

## Self-Review Notes

- **Spec coverage:** registration (T5), `/reading` + Privacy-Mode command style (T6), PDF intake (T7), flat-rate calc + parity gate (T2), headcount resolution with visible source (T4/T8), ledger to `House Fund.xlsm` via openpyxl (T3), group-in/DM-out send (T8), hidden auto-start (T10), retire WhatsApp/COM (T11), non-technical handoff (T12). All spec sections map to a task.
- **No placeholders:** every code step contains complete, runnable code; every run step has an expected result.
- **Type consistency:** `compute_split` return shape (`rate`/`hf_part`/`split[room].{usage,total_charge,per_person,num_people}`) is defined in T2 and consumed unchanged in T3 (`append_cycle`) and T8 (`_current_split`, `generate_messages`). `Store` method names used in T5–T8 match their definitions in T4.
- **Verification:** parity is a hard automated gate (T2) against Excel's own cached numbers; T9 is a live end-to-end smoke test on a workbook copy before touching the real ledger.
```
