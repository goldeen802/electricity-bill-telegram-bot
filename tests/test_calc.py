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
