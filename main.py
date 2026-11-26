def calculate_slab_water_charge(kl_used, slabs):
    """Calculate progressive water charges across kilolitre (kL) consumption slabs."""
    charge = 0.0
    previous_limit = 0.0

    for upper_kl, rate_per_kl in slabs:
        if kl_used > previous_limit:
            slab_kl = min(kl_used, upper_kl) - previous_limit
            charge += slab_kl * rate_per_kl
            previous_limit = upper_kl
        else:
            break

    return round(charge, 2)


def calculate_penalties(household, config):
    """Compute excessive usage, late payment, and meter/wastage penalties."""
    kl_used = household["kl_used"]
    excessive_threshold = config["excessive_kl_threshold"]

    penalty = 0.0
    reasons = []

    # Excessive consumption penalty
    if kl_used > excessive_threshold:
        excess_kl = kl_used - excessive_threshold
        excess_penalty = round(excess_kl * config["excess_penalty_per_kl"], 2)
        penalty += excess_penalty
        reasons.append(f"Excess ({excess_kl:.1f} kL)")

    # Late payment penalty
    days_late = household.get("days_late", 0)
    if days_late > config["grace_days"]:
        late_penalty = config["late_fee"]
        penalty += late_penalty
        reasons.append(f"Late ({days_late}d)")

    # Optional wastage / unmetered surcharge flag
    if household.get("wastage_flag", False):
        penalty += config["wastage_penalty"]
        reasons.append("Wastage")

    return round(penalty, 2), ", ".join(reasons) if reasons else "None"


def evaluate_household_bill(household, config):
    """Calculate a single household's monthly water bill and usage classification."""
    kl_used = max(0.0, float(household["kl_used"]))
    members = max(1, int(household.get("members", 4)))

    water_charge = calculate_slab_water_charge(kl_used, config["slabs"])
    fixed_fee = round(config["fixed_fee"], 2)
    penalty, penalty_notes = calculate_penalties(
        {"kl_used": kl_used, "members": members, "days_late": household.get("days_late", 0), "wastage_flag": household.get("wastage_flag", False)},
        config,
    )

    total_bill = round(water_charge + fixed_fee + penalty, 2)

    # Standard benchmark: e.g., 135 litres per capita per day (lpcd) * 30 days = 4.05 kL/person/month
    expected_kl = round((members * config["lpcd_benchmark"] * 30) / 1000.0, 2)
    is_excessive = (kl_used > config["excessive_kl_threshold"]) or (kl_used > expected_kl * config["excess_ratio_limit"])

    if kl_used > config["excessive_kl_threshold"] or kl_used > expected_kl * 1.40:
        usage_status = "EXCESSIVE"
    elif kl_used > expected_kl * 1.15:
        usage_status = "ABOVE AVG"
    else:
        usage_status = "NORMAL"

    return {
        "household_id": household["household_id"],
        "head_name": household["head_name"],
        "members": members,
        "kl_used": round(kl_used, 2),
        "expected_kl": expected_kl,
        "water_charge": water_charge,
        "fixed_fee": fixed_fee,
        "penalty": penalty,
        "penalty_notes": penalty_notes,
        "total_bill": total_bill,
        "is_excessive": is_excessive,
        "usage_status": usage_status,
    }


def compare_households(results):
    """Compare consumption patterns across households and print a detailed report."""
    total_kl = round(sum(r["kl_used"] for r in results), 2)
    avg_kl = round(total_kl / len(results), 2) if results else 0.0
    total_revenue = round(sum(r["total_bill"] for r in results), 2)

    highest = results[0]
    lowest = results[0]
    for r in results[1:]:
        if r["kl_used"] > highest["kl_used"]:
            highest = r
        if r["kl_used"] < lowest["kl_used"]:
            lowest = r

    print("=" * 106)
    print("PROGRESSIVE WATER TARIFF & CONSUMPTION ANALYSIS")
    print("=" * 106)
    print(
        f"{'ID':<6} {'Household':<15} {'Mbr':>3} {'Used(kL)':>8} {'Exp(kL)':>8} "
        f"{'Water(₹)':>9} {'Fixed(₹)':>8} {'Pen(₹)':>7} {'Bill(₹)':>9} {'Status':<11} {'Notes'}"
    )
    print("-" * 106)

    for r in results:
        diff_pct = ((r["kl_used"] - avg_kl) / avg_kl * 100) if avg_kl > 0 else 0.0
        sign = "+" if diff_pct >= 0 else ""
        print(
            f"{r['household_id']:<6} {r['head_name']:<15} {r['members']:>3} {r['kl_used']:>8.2f} "
            f"{r['expected_kl']:>8.2f} {r['water_charge']:>9.2f} {r['fixed_fee']:>8.2f} "
            f"{r['penalty']:>7.2f} {r['total_bill']:>9.2f} {r['usage_status']:<11} "
            f"{sign}{diff_pct:.1f}% vs avg | {r['penalty_notes']}"
        )

    print("-" * 106)
    print(f"Total Water Consumed : {total_kl:.2f} kL | Average per Household : {avg_kl:.2f} kL")
    print(f"Highest Consumer     : {highest['head_name']} ({highest['household_id']}) - {highest['kl_used']:.2f} kL")
    print(f"Lowest Consumer      : {lowest['head_name']} ({lowest['household_id']}) - {lowest['kl_used']:.2f} kL")
    print(f"Total Billed Amount  : ₹{total_revenue:.2f}")

    excessive_list = [r for r in results if r["is_excessive"]]
    print("\n--- Excessive Usage Alerts ---")
    if not excessive_list:
        print("No households flagged for excessive usage.")
    else:
        for item in excessive_list:
            print(
                f"ALERT: {item['household_id']} ({item['head_name']}) used {item['kl_used']:.2f} kL "
                f"(Expected ~{item['expected_kl']:.2f} kL) -> Bill: ₹{item['total_bill']:.2f}"
            )
    print("=" * 106 + "\n")


def main():
    tariff_config = {
        "slabs": [
            (10.0, 8.0),             # 0 - 10 kL @ ₹8/kL
            (20.0, 15.0),            # 10 - 20 kL @ ₹15/kL
            (35.0, 25.0),            # 20 - 35 kL @ ₹25/kL
            (float("inf"), 40.0),    # Above 35 kL @ ₹40/kL
        ],
        "fixed_fee": 75.0,           # Monthly meter & maintenance fee in INR
        "excessive_kl_threshold": 30.0,
        "excess_penalty_per_kl": 12.0,
        "lpcd_benchmark": 135.0,     # Litres per capita per day
        "excess_ratio_limit": 1.35,  # Flag if > 135% of expected family usage
        "grace_days": 5,
        "late_fee": 50.0,
        "wastage_penalty": 100.0,
    }

    households = [
        {"household_id": "H01", "head_name": "Srinivas Rao", "members": 4, "kl_used": 14.5, "days_late": 0, "wastage_flag": False},
        {"household_id": "H02", "head_name": "Lakshmi Devi", "members": 3, "kl_used": 11.0, "days_late": 7, "wastage_flag": False},
        {"household_id": "H03", "head_name": "Prasad Reddy", "members": 4, "kl_used": 38.0, "days_late": 2, "wastage_flag": True},
        {"household_id": "H04", "head_name": "Farhan Khan", "members": 5, "kl_used": 28.5, "days_late": 0, "wastage_flag": False},
        {"household_id": "H05", "head_name": "Deepa Menon", "members": 2, "kl_used": 19.0, "days_late": 0, "wastage_flag": False},
    ]

    evaluated = [evaluate_household_bill(hh, tariff_config) for hh in households]
    compare_households(evaluated)


if __name__ == "__main__":
    main()
