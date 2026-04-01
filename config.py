# config.py
# Central configuration file for the nutrition engine.
# All magic numbers and tunable parameters live here.
# Import from this file instead of hardcoding values elsewhere.

import os

# ── Activity multipliers (PAL) ─────────────────────────────────────────────
# Used to scale BMR up to TDEE based on daily movement level.
# Source: standard PAL classifications used in Turkish dietetics practice.
ACTIVITY_COEFFICIENTS = {
    "SEDENTARY": 1.3,
    "LIGHT":     1.5,
    "MODERATE":  1.7,
    "HEAVY":     1.8,
    "ATHLETE":   2.0,
}

# ── Calorie goal adjustments ───────────────────────────────────────────────
BULK_SURPLUS = 300   # kcal added on top of TDEE for muscle gain
CUT_DEFICIT  = 400   # kcal subtracted from TDEE for fat loss

# ── Minimum calorie floor ──────────────────────────────────────────────────
# Prevents dangerously low intake during cut phase.
# The most restrictive of these three floors applies.
# Sources: Harvard Health, Roth per-kg guideline, ISSN ratio recommendation.
MIN_CALORIE_HARVARD       = 1500   # absolute floor (kcal)
MIN_CALORIE_ROTH_PER_KG   = 30     # kcal per kg body weight
MIN_CALORIE_ISSN_RATIO    = 0.75   # fraction of TDEE

# ── Protein targets (g per kg body weight) ────────────────────────────────
# Higher intake during cut preserves lean mass under caloric deficit.
PROTEIN_BULK_PER_KG     = 2.0
PROTEIN_CUT_PER_KG      = 2.2
PROTEIN_MAINTAIN_PER_KG = 1.8

# ── Fat floor ─────────────────────────────────────────────────────────────
# Ensures hormonal function is not compromised by excessively low fat intake.
FAT_MIN_ENERGY_RATIO = 0.20   # minimum fat as fraction of total calories
FAT_MIN_PER_KG       = 0.5    # absolute floor in g/kg

# ── Carbohydrate floor ────────────────────────────────────────────────────
CARB_MIN_PER_KG = 3   # g/kg; prevents excessive carb restriction

# ── Macro target bands ────────────────────────────────────────────────────
# Optimizer penalizes solutions outside these ranges.
# Source: TÜBER 2022 general population recommendations.
CARB_PCT_MIN = 0.45
CARB_PCT_MAX = 0.60
FAT_PCT_MIN  = 0.25
FAT_PCT_MAX  = 0.30

# ── Exchange group definitions ────────────────────────────────────────────
# Each group represents one serving (1 exchange) with its macronutrient content.
# Calories are derived from standard Atwater factors: carb=4, protein=4, fat=9.
# Source: Turkish Dietary Exchange List (TDD).
# Note: meat is split into lean and medium to allow body-composition-aware planning.
EXCHANGE_GROUPS = {
    "milk_yogurt": {"carb": 9,  "protein": 6, "fat": 6, "calories": 9*4 + 6*4 + 6*9},
    "meat_lean":   {"protein": 6, "fat": 3,              "calories": 6*4 + 3*9},
    "meat_medium": {"protein": 6, "fat": 5,              "calories": 6*4 + 5*9},
    "bread":       {"carb": 15, "protein": 2,            "calories": 15*4 + 2*4},
    "fruit":       {"carb": 15,                          "calories": 15*4},
    "vegetable":   {"carb": 6,  "protein": 2,            "calories": 6*4 + 2*4},
    "oil":         {"fat": 5,                            "calories": 5*9},
    "oilseed":     {"protein": 2, "fat": 5,              "calories": 2*4 + 5*9},
}

# ── Exchange count recommendations by calorie tier ────────────────────────
# Fixed groups are assigned by calorie goal before the optimizer runs.
# Thresholds derived from standard Turkish dietetics practice and case analysis.
EXCHANGE_RECOMMENDATIONS = {
    "milk_yogurt": [
        {"max_kcal": 1800, "count": 1},
        {"max_kcal": 2500, "count": 2},
        {"max_kcal": 9999, "count": 4},
    ],
    "fruit": [
        {"max_kcal": 1800, "count": 2},
        {"max_kcal": 2500, "count": 3},
        {"max_kcal": 9999, "count": 5},
    ],
    "vegetable": [
        {"max_kcal": 1800, "count": 2},
        {"max_kcal": 2500, "count": 3},
        {"max_kcal": 9999, "count": 4},
    ],
    "oilseed": [
        {"max_kcal": 2500, "count": 1},
        {"max_kcal": 9999, "count": 2},
    ],
}

# ── Exchange optimizer limits ─────────────────────────────────────────────
# Hard caps prevent physiologically unrealistic meal plans.
MAX_MEAT_EXCHANGE  = 10   # total meat (lean + medium) per day
MAX_LEAN_EXCHANGE  = 6    # lean meat ceiling; remainder filled by medium
MAX_OIL_EXCHANGE   = 6    # added oil ceiling
CALORIE_TOLERANCE  = 50   # acceptable deviation from calorie goal (kcal)

# ── Meal distribution: calorie share ranges ───────────────────────────────
# Each meal must fall within these bounds as a fraction of total daily calories.
# Ranges derived from 5-case dietitian analysis + TÜBER 2022 meal frequency guidance.
MEAL_PCT_RANGES = {
    "breakfast":       (0.16, 0.22),
    "pre_workout":     (0.08, 0.13),
    "lunch":           (0.20, 0.33),
    "afternoon_snack": (0.06, 0.12),
    "dinner":          (0.20, 0.33),
    "pre_sleep":       (0.03, 0.08),
}

# ── Meal distribution: fixed assignments (Layer 1) ────────────────────────
# These exchanges are always assigned to specific meals regardless of calorie goal.
# Breakfast composition is evidence-based: 2 eggs + 1 cheese + bread + olive oil + honey.
# Pre-workout / afternoon / pre-sleep each receive 1 milk_yogurt for protein continuity.
# Breakfast bread count and oil scale with calorie goal to keep breakfast in its % range.
def get_meal_fixed(calorie_goal: float) -> dict:
    if calorie_goal < 2500:
        breakfast = {"meat_medium": 3, "bread": 2, "oil": 1.0, "fruit": 1}
    elif calorie_goal < 3500:
        breakfast = {"meat_medium": 3, "bread": 3, "oil": 2.0, "fruit": 1}
    else:
        breakfast = {"meat_medium": 3, "bread": 4, "oil": 2.0, "fruit": 2}

    return {
        "breakfast":       breakfast,
        "pre_workout":     {"milk_yogurt": 1},
        "afternoon_snack": {"milk_yogurt": 1},
        "pre_sleep":       {"milk_yogurt": 1},
    }

# ── Body composition thresholds ───────────────────────────────────────────
BULK_WARN_FAT_PCT = 18.0
BULK_STOP_FAT_PCT = 20.0
WHTR_THRESHOLD    = 0.5

# ── FFMI classification ───────────────────────────────────────────────────
# Fat-Free Mass Index benchmarks for natural male athletes.
# Source: Kouri et al. (1995).
FFMI_CLASSES = {
    "Below Average":          {"max": 17},
    "Average":                {"min": 17, "max": 19},
    "Above Average":          {"min": 19, "max": 21},
    "Good - Serious Athlete": {"min": 21, "max": 22},
    "Very Advanced":          {"min": 22, "max": 23},
    "Elite Natural":          {"min": 23, "max": 25},
    "Suspect / PED":          {"min": 25, "max": 27},
    "Naturally Impossible":   {"min": 27},
}

# ── Metabolic adaptation constants ────────────────────────────────────────
ADAPTATION_DEVIATION_KG = 0.15
ADAPTATION_WEEKS        = 2
ADAPTATION_MAX_KCAL     = 100

# ── Energy equivalent of body fat ─────────────────────────────────────────
KG_FAT_KCAL = 7700

# ── Runtime mode ──────────────────────────────────────────────────────────
# Controls logging behavior: LOCAL prints to stdout, PRODUCTION uses structured logging.
RUN_MODE = os.getenv("RUN_MODE", "LOCAL")