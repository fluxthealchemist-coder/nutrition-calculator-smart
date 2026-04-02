# exchange.py
# Two responsibilities:
#   1. Determine fixed exchange counts (milk, fruit, vegetable, oilseed) from
#      calorie tier tables, then run a smart optimizer to find the best
#      bread / lean meat / medium meat / oil combination.
#   2. Distribute the resulting exchanges across 6 meals using a two-layer
#      approach: fixed assignments first, then brute-force over the remainder.
#
# Smart optimizer vs brute-force:
#   Brute-force iterates over all four variables simultaneously (O(n^4)).
#   Smart fixes a bread count and a lean_ratio, then derives meat and oil
#   analytically from macro targets. This reduces the search space to O(n^2)
#   while still finding near-optimal solutions.

import numpy as np
from typing import List

from config import (
    EXCHANGE_GROUPS,
    EXCHANGE_RECOMMENDATIONS,
    MAX_MEAT_EXCHANGE,
    MAX_LEAN_EXCHANGE,
    MAX_OIL_EXCHANGE,
    CALORIE_TOLERANCE,
    FAT_PCT_MIN,
    FAT_PCT_MAX,
    MEAL_PCT_RANGES,
    get_meal_fixed,
)


# ── Helpers ───────────────────────────────────────────────────────────────

def get_exchange_macros(group_code: str, count: float) -> dict:
    """
    Returns the total macros and calories for `count` servings of `group_code`.
    Missing macro keys default to 0 so callers never need to guard for None.

    Args:
        group_code:  key in EXCHANGE_GROUPS (e.g. "bread", "meat_lean")
        count:       number of exchanges (may be fractional, e.g. 1.5)

    Returns:
        dict with keys: protein_g, carb_g, fat_g, calories
    """
    group = EXCHANGE_GROUPS.get(group_code)
    if group is None:
        raise ValueError(f"Unknown exchange group: '{group_code}'")

    return {
        "protein_g": group.get("protein", 0) * count,
        "carb_g":    group.get("carb",    0) * count,
        "fat_g":     group.get("fat",     0) * count,
        "calories":  group["calories"]        * count,
    }


def get_recommended_count(group: str, calorie_goal: float) -> int:
    """
    Looks up the recommended exchange count for a fixed group based on the
    calorie tier table in EXCHANGE_RECOMMENDATIONS.

    Args:
        group:         one of milk_yogurt / fruit / vegetable / oilseed
        calorie_goal:  daily calorie target in kcal

    Returns:
        recommended serving count for that calorie level
    """
    # Iterate tiers from lowest to highest; return on first match
    for tier in EXCHANGE_RECOMMENDATIONS[group]:
        if calorie_goal <= tier["max_kcal"]:
            return tier["count"]


def calc_meal_macros(exchanges: dict) -> tuple:
    """
    Sums macros across all exchange groups in a single meal.

    Args:
        exchanges:  dict mapping group_code → count for one meal

    Returns:
        (kcal, protein_g, carb_g, fat_g) as floats
    """
    kcal = protein = carb = fat = 0.0
    for group_code, count in exchanges.items():
        if count <= 0:
            continue
        g = EXCHANGE_GROUPS[group_code]
        kcal    += g["calories"]        * count
        protein += g.get("protein", 0)  * count
        carb    += g.get("carb",    0)  * count
        fat     += g.get("fat",     0)  * count
    return kcal, protein, carb, fat


# ── Layer 1: fixed exchange counts ────────────────────────────────────────

def get_fixed_exchanges(calorie_goal: float) -> dict:
    """
    Assigns serving counts to the four groups whose amounts are determined
    solely by the calorie tier (not by the optimizer).

    These four groups are nutritionally essential and their quantities are
    standardised by calorie level in Turkish dietetics practice. They are
    locked in before the optimizer runs so the optimizer only needs to solve
    for bread, meat, and oil.

    Args:
        calorie_goal:  daily calorie target in kcal

    Returns:
        dict with counts for milk_yogurt, fruit, vegetable, oilseed
        plus a nested total_macros summary
    """
    groups = {
        "milk_yogurt": get_recommended_count("milk_yogurt", calorie_goal),
        "fruit":       get_recommended_count("fruit",       calorie_goal),
        "vegetable":   get_recommended_count("vegetable",   calorie_goal),
        "oilseed":     get_recommended_count("oilseed",     calorie_goal),
    }

    # Accumulate fixed group macro totals so the optimizer can compute
    # remaining calories and macros correctly
    total = {"protein_g": 0.0, "carb_g": 0.0, "fat_g": 0.0, "calories": 0.0}
    for group_code, count in groups.items():
        m = get_exchange_macros(group_code, count)
        for key in total:
            total[key] += m[key]

    return {**groups, "total_macros": total}


# ── Layer 2: smart optimizer ──────────────────────────────────────────────

def get_protein_target(calorie_goal: float, fixed: dict) -> float:
    """
    Estimates the achievable protein ceiling given the exchange system constraints.

    The per-kg ideal is often unreachable within the exchange system because
    meat exchanges also carry fat, which pushes total calories over the target
    before the protein goal is met. This function calculates the realistic
    ceiling instead:

        fixed group protein
        + protein from estimated bread count (at 52.5% carb target)
        + protein from max lean meat exchanges

    Args:
        calorie_goal:  daily calorie target in kcal
        fixed:         output of get_fixed_exchanges()

    Returns:
        protein target in grams
    """
    fixed_macros = fixed["total_macros"]
    fixed_carb_g = fixed_macros["carb_g"]
    fixed_prot_g = fixed_macros["protein_g"]

    # Estimate bread count at the midpoint of the 45-60% carb target band
    avg_carb_target   = calorie_goal * 0.525 / 4
    bread_count_est   = round(
        ((avg_carb_target - fixed_carb_g) / EXCHANGE_GROUPS["bread"]["carb"]) * 2
    ) / 2
    bread_protein_est = bread_count_est * EXCHANGE_GROUPS["bread"].get("protein", 0)

    # Ceiling protein from lean meat at the configured maximum
    lean_protein_max = MAX_LEAN_EXCHANGE * EXCHANGE_GROUPS["meat_lean"]["protein"]

    return fixed_prot_g + bread_protein_est + lean_protein_max


def _run_smart(calorie_goal: float, fixed: dict, protein_target: float,
               calorie_tol: float) -> dict:
    """
    Core smart optimizer loop.

    For each bread count (0 to 25, step 0.5) and each lean_ratio
    (0%, 25%, 50%, 75%, 100%), the optimizer:
        1. Computes remaining protein after fixed groups and bread
        2. Splits total meat needed into lean and medium using lean_ratio
        3. Caps lean at MAX_LEAN_EXCHANGE and medium by remaining fat budget
        4. Derives oil analytically from the remaining fat budget
        5. Scores the solution and keeps the best

    Why lean_ratio instead of iterating lean and medium separately?
        Iterating both independently is O(n^2) per bread count.
        Using a ratio reduces it to O(n) per bread count while still
        exploring the full lean/medium spectrum.

    Scoring (lower is better):
        calorie deviation   weight ×1
        protein deviation   weight ×4
        fat % outside band  weight ×10
        lean/medium imbal.  weight ×20 (target lean share 40-70%)

    Args:
        calorie_goal:    daily calorie target in kcal
        fixed:           output of get_fixed_exchanges()
        protein_target:  output of get_protein_target()
        calorie_tol:     maximum acceptable calorie deviation

    Returns:
        best solution dict, or None if no solution found within tolerance
    """
    fixed_macros = fixed["total_macros"]
    fixed_prot_g = fixed_macros["protein_g"]
    fixed_fat_g  = fixed_macros["fat_g"]
    fixed_kcal   = fixed_macros["calories"]

    EG = EXCHANGE_GROUPS

    best       = None
    best_score = float("inf")

    for b in np.arange(0, 25.5, 0.5):
        for lean_ratio in [0.0, 0.25, 0.5, 0.75, 1.0]:

            bread_protein = b * EG["bread"].get("protein", 0)
            bread_carb    = b * EG["bread"]["carb"]
            bread_kcal_v  = b * EG["bread"]["calories"]

            # Remaining protein that meat must cover after fixed groups and bread
            rem_protein = max(protein_target - fixed_prot_g - bread_protein, 0)

            # Fat budget targeting the 27.5% midpoint of the 25-30% band
            rem_fat = (calorie_goal * 0.275 / 9) - fixed_fat_g

            # Total meat needed to cover remaining protein
            total_meat_needed = round(
                (rem_protein / EG["meat_lean"]["protein"]) * 2
            ) / 2
            total_meat_needed = min(total_meat_needed, MAX_MEAT_EXCHANGE)

            # Split meat into lean and medium using lean_ratio
            l = round(total_meat_needed * lean_ratio * 2) / 2
            m = round(total_meat_needed * (1 - lean_ratio) * 2) / 2

            # Cap medium by fat budget — prevent fat overshoot
            max_med_by_fat = max(int((rem_fat / EG["meat_medium"]["fat"]) * 2) / 2, 0)
            m = min(m, max_med_by_fat)

            # Cap lean at configured maximum
            l = min(l, MAX_LEAN_EXCHANGE)

            lean_protein_v   = l * EG["meat_lean"]["protein"]
            lean_fat_v       = l * EG["meat_lean"]["fat"]
            lean_kcal_v      = l * EG["meat_lean"]["calories"]

            medium_protein_v = m * EG["meat_medium"]["protein"]
            medium_fat_v     = m * EG["meat_medium"]["fat"]
            medium_kcal_v    = m * EG["meat_medium"]["calories"]

            # Derive oil from remaining fat budget after meat
            rem_fat     -= lean_fat_v + medium_fat_v
            o            = max(round((rem_fat / EG["oil"]["fat"]) * 2) / 2, 0)
            o            = min(o, MAX_OIL_EXCHANGE)
            oil_fat_v    = o * EG["oil"]["fat"]
            oil_kcal_v   = o * EG["oil"]["calories"]

            var_kcal   = bread_kcal_v + lean_kcal_v + medium_kcal_v + oil_kcal_v
            total_kcal = fixed_kcal + var_kcal

            # Hard constraint: calorie deviation must be within tolerance
            if abs(total_kcal - calorie_goal) > calorie_tol:
                continue

            total_prot  = fixed_prot_g + bread_protein + lean_protein_v + medium_protein_v
            total_fat_v = fixed_fat_g  + lean_fat_v    + medium_fat_v   + oil_fat_v
            fat_pct     = (total_fat_v * 9) / total_kcal * 100

            # Soft penalty: fat outside 25-30% band
            fat_penalty = (max(0, fat_pct - FAT_PCT_MAX * 100) +
                           max(0, FAT_PCT_MIN * 100 - fat_pct))

            # Soft penalty: lean/medium imbalance (target lean share 40-70%)
            meat_total = l + m
            if meat_total > 0:
                lean_share      = l / meat_total
                balance_penalty = (max(0, 0.4 - lean_share) +
                                   max(0, lean_share - 0.7))
            else:
                balance_penalty = 0

            kcal_diff    = abs(total_kcal - calorie_goal)
            protein_diff = abs(total_prot - protein_target)

            score = (kcal_diff
                     + protein_diff    * 4
                     + fat_penalty     * 10
                     + balance_penalty * 20)

            if score < best_score:
                best_score = score
                best = {
                    "bread":        b,
                    "meat_lean":    l,
                    "meat_medium":  m,
                    "oil":          o,
                    "total_kcal":   total_kcal,
                    "total_protein": total_prot,
                    "bread_protein": bread_protein,
                    "bread_carb":    bread_carb,
                    "lean_fat":      lean_fat_v,
                    "medium_fat":    medium_fat_v,
                    "oil_fat":       oil_fat_v,
                }

    return best


def optimize_exchanges(calorie_goal: float, goal: str, weight_kg: float) -> dict:
    """
    Public entry point for the smart optimizer.

    Attempts to find a solution within CALORIE_TOLERANCE. If none is found,
    automatically retries with a relaxed tolerance of 150 kcal and logs a warning.

    Args:
        calorie_goal:  daily calorie target in kcal
        goal:          BULK / CUT / MAINTAIN
        weight_kg:     body weight in kg

    Returns:
        dict with all exchange group counts and a nested total_macros summary

    Raises:
        RuntimeError: if no solution found even with relaxed tolerance
    """
    fixed          = get_fixed_exchanges(calorie_goal)
    protein_target = get_protein_target(calorie_goal, fixed)

    # First attempt within the configured tolerance
    result = _run_smart(calorie_goal, fixed, protein_target, CALORIE_TOLERANCE)

    # If no solution found, relax tolerance and retry
    if result is None:
        print(f"⚠ No solution within {CALORIE_TOLERANCE} kcal — retrying with 150 kcal tolerance...")
        result = _run_smart(calorie_goal, fixed, protein_target, 150)

    if result is None:
        raise RuntimeError(
            "Smart optimizer found no solution even with relaxed tolerance. "
            "Try adjusting exchange limits in config.py."
        )

    # Build full macro summary from the winning combination
    fixed_macros = fixed["total_macros"]

    bread_m  = get_exchange_macros("bread",       result["bread"])
    lean_m   = get_exchange_macros("meat_lean",   result["meat_lean"])
    medium_m = get_exchange_macros("meat_medium", result["meat_medium"])
    oil_m    = get_exchange_macros("oil",         result["oil"])

    total_macros = {
        "protein_g": (fixed_macros["protein_g"]
                      + bread_m["protein_g"]
                      + lean_m["protein_g"]
                      + medium_m["protein_g"]),
        "carb_g":    fixed_macros["carb_g"] + bread_m["carb_g"],
        "fat_g":     (fixed_macros["fat_g"]
                      + lean_m["fat_g"]
                      + medium_m["fat_g"]
                      + oil_m["fat_g"]),
        "calories":  result["total_kcal"],
    }

    return {
        **{k: v for k, v in fixed.items() if k != "total_macros"},
        "bread":        result["bread"],
        "meat_lean":    result["meat_lean"],
        "meat_medium":  result["meat_medium"],
        "oil":          result["oil"],
        "total_macros": total_macros,
    }


# ── Meal distribution ─────────────────────────────────────────────────────

# Display names used by main.py when printing the meal plan
MEAL_NAMES = {
    "breakfast":       "Kahvaltı",
    "pre_workout":     "Ant. Öncesi",
    "lunch":           "Öğle",
    "afternoon_snack": "İkindi",
    "dinner":          "Akşam",
    "pre_sleep":       "Uyku Öncesi",
}


def _build_meals(assignments: dict, meal_fixed: dict) -> dict:
    """
    Merges the fixed meal assignments (Layer 1) with the variable assignments
    produced by the meal distributor optimizer (Layer 2).

    Fixed assignments are copied first so they are never overwritten.
    Variable assignments are then added on top using += semantics.

    Args:
        assignments:  variable exchanges per meal keyed by meal name
        meal_fixed:   fixed exchanges per meal from get_meal_fixed()

    Returns:
        complete meal dict: {meal_key: {group_code: count}}
    """
    # Start from a fresh copy of fixed assignments so the original is not mutated
    meals = {k: dict(v) for k, v in meal_fixed.items()}

    # Ensure every meal key exists even if it has no fixed assignments
    for key in MEAL_NAMES:
        if key not in meals:
            meals[key] = {}

    # Add variable assignments on top of fixed ones
    for key, ex in assignments.items():
        for group_code, count in ex.items():
            meals[key][group_code] = meals[key].get(group_code, 0) + count

    return meals


def _check_meal_pcts(meals: dict, total_kcal: float) -> bool:
    """
    Returns True only if every meal's calorie share falls within its
    configured range in MEAL_PCT_RANGES.

    Used as a hard filter — combinations that fail this check are discarded
    immediately without being scored.

    Args:
        meals:      complete meal dict from _build_meals()
        total_kcal: sum of all meal calories

    Returns:
        True if all meals are within range, False otherwise
    """
    for key, (lo, hi) in MEAL_PCT_RANGES.items():
        kcal = calc_meal_macros(meals[key])[0]
        if not (lo <= kcal / total_kcal <= hi):
            return False
    return True


def _concentration_penalty(dist: dict, total: float) -> float:
    """
    Penalizes solutions where one meal receives more than 50% of a group's
    total exchanges. Penalty grows quadratically above the 50% threshold.

    Why quadratic?
        A linear penalty would treat a 60% share and an 80% share as
        proportionally equivalent. Quadratic growth makes extreme imbalances
        much more costly, pushing the optimizer toward even distribution
        without hard-blocking slightly uneven splits.

    Args:
        dist:   {meal_key: count} for one exchange group across eligible meals
        total:  total exchanges of that group across all meals

    Returns:
        non-negative penalty value
    """
    if total <= 0:
        return 0.0
    penalty = 0.0
    for count in dist.values():
        share = count / total
        # Only penalize shares above 50%
        penalty += max(0, share - 0.5) ** 2 * 50
    return penalty


def _solution_score(meals: dict, total_kcal: float) -> float:
    """
    Scores a meal distribution solution. Lower is better.

    Two components:
        1. Sum of each meal's deviation from the midpoint of its target range.
        2. Concentration penalties for bread, meats, oil, and fruit to prevent
           the optimizer from piling one group into a single meal.

    Args:
        meals:      complete meal dict from _build_meals()
        total_kcal: sum of all meal calories

    Returns:
        scalar score (non-negative float)
    """
    # Component 1: deviation from target midpoints
    pct_score = 0.0
    for key, (lo, hi) in MEAL_PCT_RANGES.items():
        mid = (lo + hi) / 2
        pct = calc_meal_macros(meals[key])[0] / total_kcal
        pct_score += abs(pct - mid)

    # Component 2: extract per-meal counts for concentration penalty
    b_pre   = meals["pre_workout"].get("bread", 0)
    b_lunch = meals["lunch"].get("bread", 0)
    b_din   = meals["dinner"].get("bread", 0)

    l_lunch = meals["lunch"].get("meat_lean", 0)
    l_din   = meals["dinner"].get("meat_lean", 0)

    m_lunch = meals["lunch"].get("meat_medium", 0)
    m_din   = meals["dinner"].get("meat_medium", 0)

    o_lunch = meals["lunch"].get("oil", 0)
    o_din   = meals["dinner"].get("oil", 0)

    f_pre  = meals["pre_workout"].get("fruit", 0)
    f_aft  = meals["afternoon_snack"].get("fruit", 0)
    f_slp  = meals["pre_sleep"].get("fruit", 0)

    conc = 0.0
    # Bread distributed across pre-workout / lunch / dinner
    conc += _concentration_penalty(
        {"pre_workout": b_pre, "lunch": b_lunch, "dinner": b_din},
        b_pre + b_lunch + b_din)
    # Lean meat split between lunch and dinner
    conc += _concentration_penalty(
        {"lunch": l_lunch, "dinner": l_din},
        l_lunch + l_din)
    # Medium meat split between lunch and dinner
    conc += _concentration_penalty(
        {"lunch": m_lunch, "dinner": m_din},
        m_lunch + m_din)
    # Oil split between lunch and dinner
    conc += _concentration_penalty(
        {"lunch": o_lunch, "dinner": o_din},
        o_lunch + o_din)
    # Fruit spread across pre-workout / afternoon snack / pre-sleep
    conc += _concentration_penalty(
        {"pre_workout": f_pre, "afternoon_snack": f_aft, "pre_sleep": f_slp},
        f_pre + f_aft + f_slp)

    return pct_score + conc


def distribute_meals(exchanges: dict, calorie_goal: float,
                     top_n: int = 4) -> List[dict]:
    """
    Distributes daily exchanges across 6 meals using a two-layer approach.

    Layer 1 — Fixed assignments (get_meal_fixed):
        Breakfast always receives the standard composition (eggs, cheese, bread,
        oil, honey/fruit). Each of the three snack meals receives 1 milk_yogurt
        to ensure protein is spread across the day (ISSN recommendation).

    Layer 2 — Brute-force over the remainder:
        After subtracting Layer 1 amounts, the optimizer iterates over all valid
        distributions of remaining bread, lean meat, medium meat, oil, and fruit
        across their eligible meals. Every combination that satisfies
        MEAL_PCT_RANGES is recorded. The top_n solutions closest to the midpoint
        of each meal's target range are returned.

    Args:
        exchanges:     output of optimize_exchanges()
        calorie_goal:  daily calorie target used to select the MEAL_FIXED tier
        top_n:         number of ranked solutions to return (default 4)

    Returns:
        list of up to top_n dicts each containing 'meals' and 'total_kcal',
        ordered best-first by _solution_score()

    Raises:
        RuntimeError: if no combination satisfies MEAL_PCT_RANGES
    """
    meal_fixed = get_meal_fixed(calorie_goal)

    # ── Subtract Layer 1 fixed breakfast amounts ──────────────────────────
    fixed_breakfast = meal_fixed["breakfast"]
    rem_medium = max(exchanges["meat_medium"] - fixed_breakfast.get("meat_medium", 0), 0)
    rem_bread  = max(exchanges["bread"]       - fixed_breakfast.get("bread",       0), 0)
    rem_oil    = max(exchanges["oil"]         - fixed_breakfast.get("oil",         0), 0)
    rem_fruit  = max(exchanges["fruit"]       - fixed_breakfast.get("fruit",       0), 0)

    # ── Subtract Layer 1 fixed snack milk_yogurt amounts ──────────────────
    fixed_milk = (meal_fixed["pre_workout"].get("milk_yogurt",       0)
                  + meal_fixed["afternoon_snack"].get("milk_yogurt", 0)
                  + meal_fixed["pre_sleep"].get("milk_yogurt",       0))
    rem_milk = max(exchanges["milk_yogurt"] - fixed_milk, 0)

    lean_count = exchanges["meat_lean"]

    # Vegetable always split evenly between lunch and dinner
    veg_lunch  = round(exchanges["vegetable"] / 2 * 2) / 2
    veg_dinner = exchanges["vegetable"] - veg_lunch

    # Oilseed always assigned entirely to afternoon snack
    oilseed_afternoon = exchanges["oilseed"]

    # Remaining milk_yogurt after snacks goes to dinner
    milk_dinner = rem_milk

    # Helper: generate 0.5-step range from 0 to n inclusive
    half = lambda n: np.arange(0, n + 0.25, 0.5)

    valid_solutions = []

    # ── Iterate over all variable distributions ───────────────────────────
    # Bread → pre_workout / lunch / dinner
    # Lean and medium meat → lunch / dinner only
    # Oil → lunch / dinner only
    # Fruit → pre_workout / afternoon_snack / pre_sleep (max 2 each)
    for b_pre in half(rem_bread):
        for b_lunch in half(rem_bread - b_pre):
            b_dinner = rem_bread - b_pre - b_lunch

            for l_lunch in half(lean_count):
                l_dinner = lean_count - l_lunch

                for m_lunch in half(rem_medium):
                    m_dinner = rem_medium - m_lunch

                    for o_lunch in half(rem_oil):
                        o_dinner = rem_oil - o_lunch

                        # Cap fruit per snack at 2 to prevent all fruit
                        # landing in a single meal
                        for f_pre in half(min(rem_fruit, 2)):
                            for f_aft in half(min(rem_fruit - f_pre, 2)):
                                f_sleep = rem_fruit - f_pre - f_aft

                                assignments = {
                                    "pre_workout": {
                                        "bread": b_pre,
                                        "fruit": f_pre,
                                    },
                                    "lunch": {
                                        "bread":       b_lunch,
                                        "meat_lean":   l_lunch,
                                        "meat_medium": m_lunch,
                                        "oil":         o_lunch,
                                        "vegetable":   veg_lunch,
                                    },
                                    "afternoon_snack": {
                                        "fruit":   f_aft,
                                        "oilseed": oilseed_afternoon,
                                    },
                                    "dinner": {
                                        "bread":       b_dinner,
                                        "meat_lean":   l_dinner,
                                        "meat_medium": m_dinner,
                                        "oil":         o_dinner,
                                        "vegetable":   veg_dinner,
                                        "milk_yogurt": milk_dinner,
                                    },
                                    "pre_sleep": {
                                        "fruit": f_sleep,
                                    },
                                }

                                meals = _build_meals(assignments, meal_fixed)
                                total_m_kcal = sum(
                                    calc_meal_macros(meals[k])[0]
                                    for k in MEAL_NAMES
                                )

                                if total_m_kcal == 0:
                                    continue

                                # Discard combinations where any meal falls
                                # outside its configured calorie share range
                                if _check_meal_pcts(meals, total_m_kcal):
                                    valid_solutions.append((meals, total_m_kcal))

    if not valid_solutions:
        raise RuntimeError(
            "Meal distributor found no solution within MEAL_PCT_RANGES. "
            "Try widening the ranges in config.py."
        )

    # Sort all valid solutions by score and return the best top_n
    top_solutions = sorted(
        valid_solutions,
        key=lambda x: _solution_score(x[0], x[1])
    )[:top_n]

    return [{"meals": m, "total_kcal": k} for m, k in top_solutions]