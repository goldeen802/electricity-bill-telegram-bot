# Part 2 — Bill Parser

## Purpose

Read the electricity bill PDF and extract the numbers needed for the
split: total amount, billing period, total kWh.

Pure local processing — **no AI, no internet, no cost.**

---

## Inputs

| Input | Source |
|-------|--------|
| `config.json` | shared (`paths.raw`, `paths.parsed`) |
| `data/raw/manifest.json` | Part 1 — used to find files where `type == "pdf"` |
| `data/raw/*.pdf` | Part 1 |

---

## Outputs

Written to `data/parsed/bill.json`:

```json
{
  "source_file": "data/raw/tnb_bill_apr.pdf",
  "billing_period_start": "2026-04-01",
  "billing_period_end": "2026-04-30",
  "total_kwh": 845,
  "total_amount": 412.50,
  "due_date": "2026-05-15",
  "currency": "MYR"
}
```

If multiple PDFs exist, decide per `config.json` or take the most
recent — see open decisions below.

---

## How to run

```bash
python bill_parser.py
```

---

## Run individually

Drop any bill PDF into `data/raw/` and create a minimal
`data/raw/manifest.json` with one item of `type: "pdf"`. No WhatsApp
needed.

---

## Dependencies

```
pdfplumber        # text-based PDF extraction
```

Optional fallback: `pymupdf` for trickier layouts.

---

## Success criteria

- `total_amount`, `billing_period`, and `total_kwh` in `bill.json`
  match the values printed on the PDF.
- Parsing fails loudly (clear error) rather than writing wrong numbers
  silently.

---

## Verification steps

1. Collect 2–3 months of real bill PDFs.
2. Run the parser on each.
3. Eyeball every field in `bill.json` against the PDF.
4. Only proceed once all months parse correctly — bill layout
   consistency is the main unknown.

---

## Risks & open decisions

- **Scanned vs text PDF.** If the utility issues image-based (scanned)
  PDFs, `pdfplumber` returns nothing. Fallback: route those to a vision
  API call (reuse Part 3's helper). Check your real bills first.
- **Layout changes.** If the utility redesigns the bill, extraction
  breaks. Keep field-extraction logic isolated and well-commented so
  it's a quick patch.
- **Multiple PDFs in one period.** Decision: which one is "the" bill?
  Default plan — take the newest by manifest timestamp; revisit if
  bills arrive split across pages/files.
