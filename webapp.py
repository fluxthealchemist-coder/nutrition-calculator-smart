# webapp.py
# Browser front-end for the nutrition engine.
# Reuses the existing pipeline (calculator.py + exchange.py) unchanged and
# renders BMR/TDEE, the exchange optimization result, and the ranked meal
# plans as an HTML page instead of stdout.
#
# Run:
#   pip install flask numpy
#   python webapp.py
# then open http://127.0.0.1:5000

from flask import Flask, render_template_string, request

from calculator import calculate_bmr, calculate_tdee, calculate_calorie_goal
from exchange import (
    optimize_exchanges,
    distribute_meals,
    calc_meal_macros,
    MEAL_NAMES,
)
from config import (
    ACTIVITY_COEFFICIENTS,
    CALORIE_TOLERANCE,
    CARB_PCT_MIN, CARB_PCT_MAX,
    FAT_PCT_MIN,  FAT_PCT_MAX,
    MEAL_PCT_RANGES,
)

app = Flask(__name__)

# Turkish display labels for exchange group codes (mirrors main.py)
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

GOALS = ["BULK", "CUT", "MAINTAIN"]


def build_result(weight, height, age, activity, goal):
    """Runs the full pipeline and returns a dict of view-model data."""
    bmr          = calculate_bmr(weight, height, age)
    tdee         = calculate_tdee(bmr, activity)
    calorie_goal = calculate_calorie_goal(tdee, goal, weight)

    exchanges = optimize_exchanges(calorie_goal, goal, weight)
    macros    = exchanges["total_macros"]

    total_kcal   = macros["calories"]
    p_pct = macros["protein_g"] * 4 / total_kcal * 100
    c_pct = macros["carb_g"]    * 4 / total_kcal * 100
    f_pct = macros["fat_g"]     * 9 / total_kcal * 100

    energy = {
        "bmr": bmr,
        "tdee": tdee,
        "calorie_goal": calorie_goal,
    }

    optimization = {
        "total_kcal": total_kcal,
        "diff": total_kcal - calorie_goal,
        "ok_kcal": abs(total_kcal - calorie_goal) <= CALORIE_TOLERANCE,
        "protein_g": macros["protein_g"],
        "p_pct": p_pct,
        "c_pct": c_pct,
        "f_pct": f_pct,
        "ok_carb": CARB_PCT_MIN * 100 <= c_pct <= CARB_PCT_MAX * 100,
        "ok_fat":  FAT_PCT_MIN  * 100 <= f_pct <= FAT_PCT_MAX  * 100,
        "carb_band": f"{CARB_PCT_MIN*100:.0f}-{CARB_PCT_MAX*100:.0f}",
        "fat_band":  f"{FAT_PCT_MIN*100:.0f}-{FAT_PCT_MAX*100:.0f}",
        "summary": [
            (EXCHANGE_LABELS[k], exchanges[k])
            for k in EXCHANGE_LABELS
        ],
    }

    # Meal distribution — up to 4 ranked solutions
    raw_solutions = distribute_meals(exchanges, calorie_goal, top_n=4)
    solutions = []
    for idx, solution in enumerate(raw_solutions):
        meals        = solution["meals"]
        sol_total    = solution["total_kcal"]
        rows         = []
        t_prot = t_carb = t_fat = 0.0

        for key, display_name in MEAL_NAMES.items():
            ex_dict = meals[key]
            kcal, prot, carb, fat = calc_meal_macros(ex_dict)
            t_prot += prot; t_carb += carb; t_fat += fat

            lo, hi   = MEAL_PCT_RANGES[key]
            share    = kcal / sol_total
            meal_e   = prot*4 + carb*4 + fat*9

            ex_parts = []
            for code, count in ex_dict.items():
                if count > 0:
                    note = (" (2 yumurta + 1 peynir)"
                            if code == "meat_medium" and key == "breakfast" else "")
                    ex_parts.append(f"{EXCHANGE_LABELS.get(code, code)}:{count}{note}")

            rows.append({
                "name": display_name,
                "kcal": kcal,
                "kcal_pct": share * 100,
                "band": f"%{lo*100:.0f}-{hi*100:.0f}",
                "ok": lo <= share <= hi,
                "p_pct": prot*4 / meal_e * 100 if meal_e else 0,
                "c_pct": carb*4 / meal_e * 100 if meal_e else 0,
                "f_pct": fat*9  / meal_e * 100 if meal_e else 0,
                "prot": prot, "carb": carb, "fat": fat,
                "exchanges": ", ".join(ex_parts),
            })

        solutions.append({
            "idx": idx + 1,
            "label": "En iyi" if idx == 0 else f"{idx+1}. alternatif",
            "total_kcal": sol_total,
            "rows": rows,
            "tp_pct": t_prot*4 / sol_total * 100,
            "tc_pct": t_carb*4 / sol_total * 100,
            "tf_pct": t_fat*9  / sol_total * 100,
            "t_prot": t_prot, "t_carb": t_carb, "t_fat": t_fat,
        })

    return {"energy": energy, "optimization": optimization, "solutions": solutions}


@app.route("/", methods=["GET", "POST"])
def index():
    # Defaults mirror the profile block in main.py
    form = {
        "weight": request.form.get("weight", "80"),
        "height": request.form.get("height", "180"),
        "age":    request.form.get("age", "26"),
        "activity": request.form.get("activity", "LIGHT"),
        "goal":     request.form.get("goal", "BULK"),
    }
    result = None
    error = None
    if request.method == "POST":
        try:
            result = build_result(
                float(form["weight"]),
                float(form["height"]),
                int(form["age"]),
                form["activity"],
                form["goal"],
            )
        except Exception as exc:  # surface any engine error in the UI
            error = str(exc)

    return render_template_string(
        TEMPLATE,
        form=form, result=result, error=error,
        activities=list(ACTIVITY_COEFFICIENTS.keys()),
        goals=GOALS,
    )


TEMPLATE = r"""
<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Beslenme Hesaplayıcı</title>
<style>
  :root { --bg:#0f1115; --card:#1a1d24; --line:#2b2f3a; --fg:#e7e9ee;
          --muted:#9aa0ac; --accent:#4f8cff; --ok:#39c07a; --bad:#ff6b6b; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--fg);
         font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }
  .wrap { max-width:1100px; margin:0 auto; padding:24px 18px 60px; }
  h1 { font-size:22px; margin:0 0 4px; }
  .sub { color:var(--muted); margin:0 0 24px; }
  .card { background:var(--card); border:1px solid var(--line);
          border-radius:12px; padding:18px 20px; margin-bottom:20px; }
  form.grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
              gap:14px; align-items:end; }
  label { display:block; font-size:12px; color:var(--muted); margin-bottom:6px;
          text-transform:uppercase; letter-spacing:.04em; }
  input, select { width:100%; padding:9px 10px; background:#0f1115;
          border:1px solid var(--line); border-radius:8px; color:var(--fg); font-size:15px; }
  button { grid-column:1/-1; padding:11px; background:var(--accent); color:#fff;
           border:none; border-radius:8px; font-size:15px; font-weight:600; cursor:pointer; }
  button:hover { filter:brightness(1.08); }
  h2 { font-size:16px; margin:0 0 14px; border-bottom:1px solid var(--line);
       padding-bottom:8px; }
  .stats { display:flex; flex-wrap:wrap; gap:22px; }
  .stat .v { font-size:24px; font-weight:700; }
  .stat .k { font-size:12px; color:var(--muted); text-transform:uppercase; }
  .chips { display:flex; flex-wrap:wrap; gap:8px; margin-top:6px; }
  .chip { background:#0f1115; border:1px solid var(--line); border-radius:20px;
          padding:5px 12px; font-size:13px; }
  .chip b { color:var(--accent); }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th, td { padding:7px 8px; text-align:right; border-bottom:1px solid var(--line);
           white-space:nowrap; }
  th:first-child, td:first-child { text-align:left; }
  td.ex { text-align:left; white-space:normal; color:var(--muted); min-width:220px; }
  tr.total td { font-weight:700; border-top:2px solid var(--line); border-bottom:none; }
  .ok { color:var(--ok); } .bad { color:var(--bad); }
  .tag { font-size:11px; padding:2px 7px; border-radius:6px; }
  .tag.ok { background:rgba(57,192,122,.15); }
  .tag.bad { background:rgba(255,107,107,.15); }
  .pill { display:inline-block; font-size:12px; color:var(--muted);
          border:1px solid var(--line); border-radius:20px; padding:2px 10px; margin-left:8px; }
  .scroll { overflow-x:auto; }
  .err { color:var(--bad); }
  details summary { cursor:pointer; }
</style>
</head>
<body>
<div class="wrap">
  <h1>Beslenme Hesaplayıcı <span class="pill">smart optimizer</span></h1>
  <p class="sub">BMR / TDEE, exchange optimizasyonu ve 6 öğünlük dağıtım.</p>

  <div class="card">
    <form class="grid" method="post">
      <div>
        <label>Kilo (kg)</label>
        <input name="weight" type="number" step="0.1" value="{{ form.weight }}" required>
      </div>
      <div>
        <label>Boy (cm)</label>
        <input name="height" type="number" step="0.1" value="{{ form.height }}" required>
      </div>
      <div>
        <label>Yaş</label>
        <input name="age" type="number" value="{{ form.age }}" required>
      </div>
      <div>
        <label>Aktivite</label>
        <select name="activity">
          {% for a in activities %}
          <option value="{{ a }}" {{ 'selected' if a == form.activity }}>{{ a }}</option>
          {% endfor %}
        </select>
      </div>
      <div>
        <label>Hedef</label>
        <select name="goal">
          {% for g in goals %}
          <option value="{{ g }}" {{ 'selected' if g == form.goal }}>{{ g }}</option>
          {% endfor %}
        </select>
      </div>
      <button type="submit">Hesapla</button>
    </form>
  </div>

  {% if error %}
    <div class="card err">Hata: {{ error }}</div>
  {% endif %}

  {% if result %}
    {% set e = result.energy %}
    {% set o = result.optimization %}
    <div class="card">
      <h2>Enerji Hesabı</h2>
      <div class="stats">
        <div class="stat"><div class="v">{{ '%.0f'|format(e.bmr) }}</div><div class="k">BMR kcal</div></div>
        <div class="stat"><div class="v">{{ '%.0f'|format(e.tdee) }}</div><div class="k">TDEE kcal</div></div>
        <div class="stat"><div class="v">{{ '%.0f'|format(e.calorie_goal) }}</div><div class="k">Hedef kcal</div></div>
      </div>
    </div>

    <div class="card">
      <h2>Exchange Optimizasyon Sonucu</h2>
      <div class="stats" style="margin-bottom:16px">
        <div class="stat">
          <div class="v">{{ '%.0f'|format(o.total_kcal) }}
            <span class="tag {{ 'ok' if o.ok_kcal else 'bad' }}">{{ '%+.0f'|format(o.diff) }}</span>
          </div>
          <div class="k">Kalori (hedefe fark)</div>
        </div>
        <div class="stat"><div class="v">{{ '%.0f'|format(o.protein_g) }}g</div><div class="k">Protein · %{{ '%.0f'|format(o.p_pct) }}</div></div>
        <div class="stat">
          <div class="v {{ 'ok' if o.ok_carb else 'bad' }}">{{ '%.1f'|format(o.c_pct) }}%</div>
          <div class="k">Karbonhidrat ({{ o.carb_band }})</div>
        </div>
        <div class="stat">
          <div class="v {{ 'ok' if o.ok_fat else 'bad' }}">{{ '%.1f'|format(o.f_pct) }}%</div>
          <div class="k">Yağ ({{ o.fat_band }})</div>
        </div>
      </div>
      <div class="chips">
        {% for name, count in o.summary %}
          <span class="chip">{{ name }} <b>{{ count }}</b></span>
        {% endfor %}
      </div>
    </div>

    {% for s in result.solutions %}
    <div class="card">
      <h2>Öğün Dağılımı — Seçenek {{ s.idx }}
        <span class="pill">{{ s.label }}</span></h2>
      <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>Öğün</th><th>Kcal</th><th>%Kal</th><th>Aralık</th><th></th>
            <th>P%</th><th>C%</th><th>F%</th><th>P(g)</th><th>C(g)</th><th>F(g)</th>
            <th style="text-align:left">Değişimler</th>
          </tr>
        </thead>
        <tbody>
          {% for r in s.rows %}
          <tr>
            <td>{{ r.name }}</td>
            <td>{{ '%.0f'|format(r.kcal) }}</td>
            <td>{{ '%.1f'|format(r.kcal_pct) }}%</td>
            <td>{{ r.band }}</td>
            <td class="{{ 'ok' if r.ok else 'bad' }}">{{ '✓' if r.ok else '✗' }}</td>
            <td>{{ '%.0f'|format(r.p_pct) }}%</td>
            <td>{{ '%.0f'|format(r.c_pct) }}%</td>
            <td>{{ '%.0f'|format(r.f_pct) }}%</td>
            <td>{{ '%.1f'|format(r.prot) }}</td>
            <td>{{ '%.1f'|format(r.carb) }}</td>
            <td>{{ '%.1f'|format(r.fat) }}</td>
            <td class="ex">{{ r.exchanges }}</td>
          </tr>
          {% endfor %}
          <tr class="total">
            <td>TOPLAM</td>
            <td>{{ '%.0f'|format(s.total_kcal) }}</td>
            <td>100%</td><td></td><td></td>
            <td>{{ '%.0f'|format(s.tp_pct) }}%</td>
            <td>{{ '%.0f'|format(s.tc_pct) }}%</td>
            <td>{{ '%.0f'|format(s.tf_pct) }}%</td>
            <td>{{ '%.1f'|format(s.t_prot) }}</td>
            <td>{{ '%.1f'|format(s.t_carb) }}</td>
            <td>{{ '%.1f'|format(s.t_fat) }}</td>
            <td></td>
          </tr>
        </tbody>
      </table>
      </div>
    </div>
    {% endfor %}
  {% endif %}
</div>
</body>
</html>
"""


if __name__ == "__main__":
    app.run(debug=True, port=5000)
