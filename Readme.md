nutrition-calculator-smart
A nutrition planning tool that calculates daily calorie and macro targets, then distributes food exchanges across 6 meals using brute-force optimization.

Built for personal use. Designed exclusively for adult males.

What it does
Calculates BMR (Harris-Benedict) and TDEE from user profile
Determines daily calorie goal based on body composition goal (bulk / cut / maintain)
Assigns fixed exchange groups (milk, fruit, vegetable, oilseed) by calorie tier
Runs a brute-smart optimizer to find the best bread / meat / oil combination
Distributes all exchanges across 6 meals while respecting per-meal calorie share ranges
Returns up to 4 ranked meal plans, best solution first
Meal structure
Meal	Calorie share
Breakfast	16–22%
Pre-workout	8–13%
Lunch	20–33%
Afternoon snack	6–12%
Dinner	20–33%
Pre-sleep	3–8%
Project structure
nutrition-calculator-smart/
├── config.py          # all constants and tunable parameters
├── calculator.py      # BMR, TDEE, calorie goal
├── exchange.py        # exchange optimizer and meal distributor
├── main.py            # pipeline entry point
└── README.md
Usage
pip install numpy
python main.py
Edit the user profile block at the top of main.py to change weight, height, age, activity level, or goal.

Nutritional references
Harris-Benedict equation (1919) — BMR formula
TÜBER 2022 — macro percentage targets
Turkish Dietary Exchange List (TDD) — exchange group definitions
ISSN / Schoenfeld & Aragon (2018) — protein distribution across meals
NHLBI — exchange tier recommendations
Notes
All code identifiers and comments are in English
UI-facing strings are in Turkish
Conventional Commits format is used for all commits