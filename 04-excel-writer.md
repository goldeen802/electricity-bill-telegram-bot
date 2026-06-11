# Part 4 — Excel Writer + Macro

## Purpose

Write the bill total and meter readings into the existing Excel
workbook, trigger the existing macro that computes each person's share,
then read the per-room results back out.

The macro is a **black box owned by the user.** This part does not
reimplement the calculation — it only fills input cells and reads
output cells.

---

## Inputs

| Input | Source |
|-------|--------|
| `config.json` | shared (`excel` block: workbook path, cells, macro name) |
| `data/parsed/bill.json` | Part 2 |
| `data/parsed/readings.json` | Part 3 |
| `House Fund.xlsm` | the user's existing macro-enabled workbook |

---

## Outputs

Written to `data/parsed/split.json`:

```json
{
  "generated_at": "2026-05-23T10:10:00",
  "billing_period": "2026-04",
  "total_amount": 412.50,
  "split": [
    { "room": "Room A", "amount": 145.20 },
    { "room": "Room B", "amount": 133.10 },
    { "room": "Room C", "amount": 134.20 }
  ]
}
```

The workbook itself is also updated and saved (the user can open it to
inspect).

---

## How it works

1. Open `House Fund.xlsm`.
2. Write `total_amount` into the cell named in
   `config.excel.input_cells.total_bill`.
3. Write each room's reading starting at
   `config.excel.input_cells.readings_start`.
4. Run the macro named in `config.excel.macro_name`.
5. Read the results from `config.excel.output_range`.
6. Save the workbook and write `split.json`.

Cell addresses and macro name are all in `config.json` — no code change
needed if the workbook layout differs.

---

## How to run

```bash
python excel_writer.py
```

---

## Run individually

Hand-write a `bill.json` and `readings.json` in `data/parsed/`, point
`config.json` at a copy of the workbook, and run. No WhatsApp or API
needed — this is the easiest part to test in isolation.

---

## Dependencies

```
openpyxl          # write cells
xlwings           # trigger the macro (or win32com)
```

**Platform constraint:** triggering an Excel macro requires
**Windows with Microsoft Excel installed.** `openpyxl` alone cannot run
macros.

---

## Success criteria

- Input cells in the workbook contain the correct bill total and
  readings.
- The macro runs without error.
- `split.json` amounts match what the workbook shows after the macro,
  and the room totals sum to `total_amount`.

---

## Verification steps

1. Hand-write known `bill.json` + `readings.json`.
2. Run on a **copy** of the workbook.
3. Open the workbook manually — confirm input cells and macro output.
4. Confirm `split.json` matches the workbook and the split sums to the
   total.

---

## Risks & open decisions

- **Windows-only.** If the next person is on Mac/Linux, the macro
  trigger fails. Alternative: reimplement the split formula in Python
  and drop the macro dependency entirely — decide based on who inherits
  this.
- **Cell mapping drift.** If the workbook layout changes, the configured
  cell addresses are wrong. Mitigation: keep all addresses in
  `config.json`; never hardcode.
- **Macro side effects.** If the macro pops dialogs or expects manual
  clicks, automation stalls. Confirm the macro runs unattended.
- **Always run on a copy** until verified — writing to the live
  workbook is not reversible by this script.
