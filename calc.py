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
