# calculator.py
# Computes BMR, TDEE, and calorie goal for a given user profile.
# All formula choices and source references are documented inline.

from config import (
    ACTIVITY_COEFFICIENTS,
    BULK_SURPLUS,
    CUT_DEFICIT,
    MIN_CALORIE_HARVARD,
    MIN_CALORIE_ROTH_PER_KG,
    MIN_CALORIE_ISSN_RATIO,
)


def calculate_bmr(weight_kg: float, height_cm: float, age: int) -> float:
    """
    Calculates Basal Metabolic Rate using the Harris-Benedict equation (1919).

    Chosen over Mifflin-St Jeor and Henry-Oxford because it is the most
    widely used formula in Turkish clinical dietetics practice, ensuring
    consistency with the reference cases this system was calibrated against.

    Args:
        weight_kg:  body weight in kilograms
        height_cm:  standing height in centimetres
        age:        age in full years

    Returns:
        BMR in kcal/day
    """
    return 66.5 + (13.75 * weight_kg) + (5.003 * height_cm) - (6.755 * age)


def calculate_tdee(bmr: float, activity: str) -> float:
    """
    Scales BMR to Total Daily Energy Expenditure using a PAL multiplier.

    Args:
        bmr:       output of calculate_bmr()
        activity:  one of SEDENTARY / LIGHT / MODERATE / HEAVY / ATHLETE

    Returns:
        TDEE in kcal/day

    Raises:
        KeyError: if activity string is not found in ACTIVITY_COEFFICIENTS
    """
    coefficient = ACTIVITY_COEFFICIENTS[activity]
    return bmr * coefficient


def calculate_min_calorie(weight_kg: float, tdee: float) -> float:
    """
    Returns the minimum safe daily calorie intake.

    Three independent floors are evaluated; the highest (most conservative)
    value is returned to protect against inadequate intake during a cut.

    Floors:
        Harvard Health absolute minimum: 1500 kcal
        Roth per-kg guideline:           30 kcal/kg
        ISSN ratio:                      75% of TDEE

    Args:
        weight_kg:  body weight in kilograms
        tdee:       total daily energy expenditure in kcal

    Returns:
        minimum safe calorie intake in kcal/day
    """
    return max(
        MIN_CALORIE_HARVARD,
        weight_kg * MIN_CALORIE_ROTH_PER_KG,
        tdee * MIN_CALORIE_ISSN_RATIO,
    )


def calculate_calorie_goal(tdee: float, goal: str, weight_kg: float) -> float:
    """
    Determines the daily calorie target based on the body composition goal.

    BULK:     TDEE + surplus (muscle gain phase)
    CUT:      TDEE - deficit, floored at the minimum safe intake
    MAINTAIN: TDEE unchanged

    Args:
        tdee:       total daily energy expenditure in kcal
        goal:       one of BULK / CUT / MAINTAIN
        weight_kg:  required to evaluate the minimum calorie floor during cut

    Returns:
        calorie goal in kcal/day

    Raises:
        ValueError: if goal string is not one of the expected values
    """
    if goal == "BULK":
        return tdee + BULK_SURPLUS
    elif goal == "CUT":
        return max(tdee - CUT_DEFICIT, calculate_min_calorie(weight_kg, tdee))
    elif goal == "MAINTAIN":
        return tdee
    else:
        raise ValueError(f"Invalid goal: '{goal}'. Expected BULK, CUT, or MAINTAIN.")