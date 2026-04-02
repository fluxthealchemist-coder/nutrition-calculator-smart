# main.py
# Entry point for the nutrition engine.
# Orchestrates the full pipeline:
#   1. Compute BMR and TDEE from user profile
#   2. Determine daily calorie goal based on body composition goal
#   3. Run smart optimizer to find the best macro distribution
#   4. Run meal distributor to generate up to 4 ranked daily meal plans
#   5. Print all results to stdout

from calculator import calculate_bmr, calculate_tdee, calculate_calorie_goal
from exchange import (
    optimize_exchanges,
    distribute_meals,
    get_fixed_exchanges,
    calc_meal_macros,
    MEAL_NAMES,
)
from config import (
    CALORIE_TOLERANCE,
    CARB_PCT_MIN, CARB_PCT_MAX,
    FAT_PCT_MIN,  FAT_PCT_MAX,
    MEAL_PCT_RANGES,
)

# ── User profile ──────────────────────────────────────────────────────────
# Modify these values to run the engine for a different user.
WEIGHT_KG = 80
HEIGHT_CM = 180
AGE       = 26
ACTIVITY  = "LIGHT"   # SEDENTARY / LIGHT / MODERATE / HEAVY / ATHLETE
GOAL      = "BULK"    # BULK / CUT / MAINTAIN

# PROTEIN_MODE is printed in the output for traceability.
# exchange_ceiling → optimizer targets the max protein the exchange system
#                    can produce (recommended)
# per_kg           → optimizer targets the per-kg ideal (often unreachable)
PROTEIN_MODE = "exchange_ceiling"


# ── Step 1: energy output ─────────────────────────────────────────────────

def print_energy(bmr: float, tdee: float, calorie_goal: float) -> None:
    """Prints BMR, TDEE and calorie goal in a readable format."""
    print(f"\n{'='*55}")
    print(f"ENERJİ HESABI")
    print(f"{'='*55}")
    print(f"BMR            : {bmr:.1f} kcal")
    print(f"TDEE           : {tdee:.1f} kcal")
    print(f"Hedef Kalori   : {calorie_goal:.1f} kcal")
    print(f"Protein Modu   : {PROTEIN_MODE}")


# ── Step 2: exchange optimizer output ─────────────────────────────────────

def print_exchanges(exchanges: dict, calorie_goal: float) -> None:
    """
    Prints the fixed exchange counts, the optimized variable counts,
    and validates the final macro percentages against target bands.

    Args:
        exchanges:     output of optimize_exchanges()
        calorie_goal:  daily calorie target in kcal
    """
    macros = exchanges["total_macros"]

    total_p_kcal = macros["protein_g"] * 4
    total_c_kcal = macros["carb_g"]    * 4
    total_f_kcal = macros["fat_g"]     * 9
    total_kcal   = macros["calories"]

    p_pct = total_p_kcal / total_kcal * 100
    c_pct = total_c_kcal / total_kcal * 100
    f_pct = total_f_kcal / total_kcal * 100

    ok_kcal = abs(total_kcal - calorie_goal) <= CALORIE_TOLERANCE
    ok_carb = CARB_PCT_MIN * 100 <= c_pct <= CARB_PCT_MAX * 100
    ok_fat  = FAT_PCT_MIN  * 100 <= f_pct <= FAT_PCT_MAX  * 100
    ok_sum  = abs(p_pct + c_pct + f_pct - 100) < 1

    print(f"\n{'='*55}")
    print(f"EXCHANGE OPTİMİZASYON SONUCU  [SMART]")
    print(f"{'='*55}")
    print(f"Kalori     : {total_kcal:.1f}  hedef:{calorie_goal:.1f}  "
          f"fark:{total_kcal - calorie_goal:+.1f}  {'✓' if ok_kcal else '✗'}")
    print(f"Protein    : {macros['protein_g']:.1f}g  %{p_pct:.1f}")
    print(f"Carb %     : {c_pct:.1f}%  "
          f"({CARB_PCT_MIN*100:.0f}-{CARB_PCT_MAX*100:.0f})  {'✓' if ok_carb else '✗'}")
    print(f"Fat %      : {f_pct:.1f}%  "
          f"({FAT_PCT_MIN*100:.0f}-{FAT_PCT_MAX*100:.0f})  {'✓' if ok_fat  else '✗'}")
    print(f"Toplam %   : {p_pct+c_pct+f_pct:.1f}%  {'✓' if ok_sum else '✗'}")

    print(f"\n--- Değişim Özeti ---")
    print(f"Süt/Yoğurt  : {exchanges['milk_yogurt']}")
    print(f"Meyve       : {exchanges['fruit']}")
    print(f"Sebze       : {exchanges['vegetable']}")
    print(f"Yağlı Tohum : {exchanges['oilseed']}")
    print(f"Ekmek       : {exchanges['bread']}")
    print(f"Et Lean     : {exchanges['meat_lean']}  "
          f"(tavuk göğsü / lor / balık)")
    print(f"Et Medium   : {exchanges['meat_medium']}  "
          f"(yumurta / peynir / orta yağlı et)")
    print(f"Yağ         : {exchanges['oil']}")


# ── Step 3: meal distribution output ──────────────────────────────────────

# Turkish display labels for exchange group codes
EXCHANGE_LABELS = {
    "milk_yogurt": "Süt/Yoğurt",
    "fruit":       "Meyve",
    "vegetable":   "Sebze",
    "oilseed":     "Yağlı Tohum",
    "bread":       "Ekmek",
    "meat_lean":   "Et Lean",
    "meat_medium": "Et Medium",
    "oil":         "Yağ",
}


def print_meal_plan(solutions: list) -> None:
    """
    Prints up to top_n ranked meal distribution solutions.

    For each solution shows:
        - per-meal calories and calorie share percentage
        - validation against MEAL_PCT_RANGES
        - per-meal macro percentages and gram amounts
        - exchange breakdown per meal

    Args:
        solutions:  output of distribute_meals() — list of dicts
                    each containing 'meals' and 'total_kcal'
    """
    col = 105  # total line width

    for idx, solution in enumerate(solutions):
        meals      = solution["meals"]
        total_kcal = solution["total_kcal"]

        label = "En iyi" if idx == 0 else f"{idx + 1}. alternatif"

        print(f"\n{'='*col}")
        print(f"ÖĞÜN DAĞILIMI — SEÇENEK {idx + 1}  ({label})")
        print(f"{'='*col}")
        print(
            f"{'Öğün':<18} {'Kcal':>6} {'%Kal':>6} {'Hedef Aralık':>14} {'✓':>2} "
            f"{'P%':>5} {'C%':>5} {'F%':>5} {'P(g)':>6} {'C(g)':>6} {'F(g)':>6}"
            f"  Değişimler"
        )
        print(f"{'-'*col}")

        total_prot = total_carb = total_fat = 0.0

        for key, display_name in MEAL_NAMES.items():
            ex_dict               = meals[key]
            kcal, prot, carb, fat = calc_meal_macros(ex_dict)

            total_prot += prot
            total_carb += carb
            total_fat  += fat

            # Validate calorie share against configured range
            kcal_pct  = kcal / total_kcal * 100
            lo, hi    = MEAL_PCT_RANGES[key]
            status    = "✓" if lo <= kcal / total_kcal <= hi else "✗"
            range_str = f"%{lo*100:.0f}-{hi*100:.0f}"

            # Per-meal macro percentages
            meal_energy = prot*4 + carb*4 + fat*9
            p_pct = prot*4 / meal_energy * 100 if meal_energy > 0 else 0
            c_pct = carb*4 / meal_energy * 100 if meal_energy > 0 else 0
            f_pct = fat*9  / meal_energy * 100 if meal_energy > 0 else 0

            # Build exchange breakdown string
            ex_parts = []
            for group_code, count in ex_dict.items():
                if count > 0:
                    label_str = EXCHANGE_LABELS.get(group_code, group_code)
                    # Clarify breakfast medium meat composition for the user
                    note = (" (2 yumurta + 1 peynir)"
                            if group_code == "meat_medium" and key == "breakfast"
                            else "")
                    ex_parts.append(f"{label_str}:{count}{note}")

            print(
                f"{display_name:<18} {kcal:>6.0f} {kcal_pct:>5.1f}% "
                f"{range_str:>14} {status:>2} "
                f"{p_pct:>4.0f}% {c_pct:>4.0f}% {f_pct:>4.0f}% "
                f"{prot:>6.1f} {carb:>6.1f} {fat:>6.1f}  "
                f"{', '.join(ex_parts)}"
            )

        # Daily totals footer
        tp_pct = total_prot*4 / total_kcal * 100
        tc_pct = total_carb*4 / total_kcal * 100
        tf_pct = total_fat*9  / total_kcal * 100

        print(f"{'-'*col}")
        print(
            f"{'TOPLAM':<18} {total_kcal:>6.0f}  100%  {'':>14} {'':>2} "
            f"{tp_pct:>4.0f}% {tc_pct:>4.0f}% {tf_pct:>4.0f}% "
            f"{total_prot:>6.1f} {total_carb:>6.1f} {total_fat:>6.1f}"
        )


# ── Pipeline ──────────────────────────────────────────────────────────────

def main():
    # Step 1: energy calculations
    bmr          = calculate_bmr(WEIGHT_KG, HEIGHT_CM, AGE)
    tdee         = calculate_tdee(bmr, ACTIVITY)
    calorie_goal = calculate_calorie_goal(tdee, GOAL, WEIGHT_KG)
    print_energy(bmr, tdee, calorie_goal)

    # Step 2: exchange optimization
    print(f"\nOptimizasyon başlıyor...", end=" ", flush=True)
    exchanges = optimize_exchanges(calorie_goal, GOAL, WEIGHT_KG)
    print("tamamlandı.")
    print_exchanges(exchanges, calorie_goal)

    # Step 3: meal distribution
    print(f"\nÖğün dağıtımı başlıyor...", end=" ", flush=True)
    solutions = distribute_meals(exchanges, calorie_goal, top_n=4)
    print(f"tamamlandı. {len(solutions)} çözüm bulundu.")
    print_meal_plan(solutions)


if __name__ == "__main__":
    main()