# Review: the book "Fat Loss Forever" and the original Numbers calculator

This document records which rules and formulas come from Layne Norton and Peter Baker's
"Fat Loss Forever" (chapters 6, 8–11), what an audit of the original `WeightLossTable.numbers`
spreadsheet found, and which design decisions in the app follow from that.
All formulas are implemented in [flt/core.py](../flt/core.py) and checked against the book's
numeric examples in [tests/test_core.py](../tests/test_core.py).

## 1. What comes from the book

### 1.1. Maintenance calories (ch. 6)

| What | Formula |
|---|---|
| BMR, Harris–Benedict (Roza revision) | men: 88.362 + 13.397·weight + 4.799·height − 5.677·age; women: 447.593 + 9.247·weight + 3.098·height − 4.330·age |
| BMR, Müller (preferred, accounts for body composition) | 13.587·LBM + 9.613·fat mass + 198·(male = 1) − 3.351·age + 674 |
| Maintenance | BMR × activity factor: 1.2 / 1.375 / 1.55 / 1.725 / 1.9 |
| "Trial and error" method | maintenance = average calories + (weight loss in kg/week × deficit factor) |

Formulas are only a starting point. The book is explicit that real data (calories plus the change
in average weight over 2–4 weeks) beats any formula. So after every cycle the app recalculates
maintenance from the actual data and offers it for the next cycle.

### 1.2. What a kilogram "costs" in kcal (ch. 6)

- fat tissue: 87% lipid × 9 kcal/g = **7830 kcal/kg**;
- lean body mass: 30% protein × 4 kcal/g = **1200 kcal/kg**;
- deficit factor = (fat fraction × 7830 + LBM fraction × 1200) / 7 — kcal per day for 1 kg of loss per week.

| Fat fraction of the weight lost | 50% | 60% | 70% | 80% | 90% |
|---|---|---|---|---|---|
| kcal/day per 1 kg/week | 645 | 740 | 834 | 930 | 1024 |

The book estimates the fat fraction from the starting body fat percentage and from whether protein
is high and resistance training is present: the more fat there is and the better the muscle is
"protected", the higher the fraction. For normal body fat with high protein and resistance
training it is 80% (factor 930).

### 1.3. Rate of loss (ch. 6, 10)

- the working range is **0.4–0.8% of body weight per week**; 1% is the upper limit, not the goal;
- daily deficit = weight × rate × factor; calorie target = maintenance − deficit;
- the first deficit week shows "extra" loss from water and glycogen — it is not judged.

### 1.4. Protein and the other macros (ch. 8)

Protein is set from lean body mass (LBM), higher in a deficit and higher with age:

| Age | Maintenance, g/kg LBM | Deficit, g/kg LBM |
|---|---|---|
| up to 30 | 1.8–2.0 | 2.2–2.4 |
| 31–40 | 2.0–2.3 | 2.4–2.8 |
| 41–50 | 2.3–2.6 | 2.8–3.1 |
| 51–60 | 2.6–2.9 | 3.1–3.5 |
| 60+ | 2.9–3.2 | 3.5–3.8 |

The remaining calories are split between carbs and fat by preference (in the app this is the
adjustable "carb share of the remainder", 60% by default). Fibre: 10–15 g per 1000 kcal.

### 1.5. How to judge progress (ch. 10)

- weigh in every morning under the same conditions; compare **weekly averages**;
- one slow week is not a reason to change the plan;
- a **plateau** is two check-ins in a row below 50% of the weekly goal *while adhering to the calories*;
- first rule out a false plateau: poor sleep, stress, illness, inaccurate logging;
- response to a plateau: −5% carbs and fat (then 10%, 15%) and/or +5–10% activity;
  **protein is never reduced**;
- the weekly balance is what matters: overeating on one day is offset across the remaining days
  of the week, not by "punishing" the next day.

### 1.6. Diet breaks, refeeds, ending the diet (ch. 9, 11)

- diet break: 2–4 weeks in a deficit, then 1–2 weeks at maintenance;
- a refeed is a day (or days) at maintenance achieved with carbs; the weekly deficit is kept;
- after the diet go straight to current maintenance with no "cheat days"; reverse diet: +2–10% carbs
  and fat per week as long as average weight rises no faster than 0.2–0.5%;
- do not start a new deficit if maintenance is below 75% of the predicted value or below 25 kcal per kg LBM.

## 2. Audit of the original Numbers spreadsheet

The spreadsheet tracked 28-day cycles (4 weeks, starting on a Monday): a parameters sheet, a daily
table (weight, body fat %, calories, macros, Garmin, steps, plan), weekly averages, a trend slope
and a ±5% band. The idea and the structure are sound and were carried over into the app.
The discrepancies found:

| # | In the spreadsheet | What is wrong | What the app does |
|---|---|---|---|
| 1 | Harris–Benedict constant 88.262 | A typo: the book has 88.362 (a 0.1 kcal difference, no practical effect) | Fixed |
| 2 | Deficit factor 840 | Close to 834 (70% fat). For normal body fat with high protein and resistance training the book gives 930 | The factor is set per cycle; a hint shows the book value for the data entered |
| 3 | Protein = 2.3 × LBM | Below the book's deficit range for ages 31–40 (2.4–2.8) | A hint with the range for your age; the default is the lower bound |
| 4 | Rate always 1% per week | That is the ceiling, not a working value (0.4–0.8%) | Default 0.7%; a warning above 0.8% |
| 5 | A field called "target calories" | It actually holds maintenance, while the deficit target is computed below it — the name misleads | Separate "maintenance" and "deficit target" |
| 6 | Cycle starting weight copied by hand from the previous week's average | If it is not updated, the first week and the "new maintenance" are computed from a stale weight and come out absurd | The start is taken automatically from the 7-day average before the cycle; manual entry only as an explicit choice |
| 7 | Trend slope over the 7 points of a single week | Far too noisy: daily swings (water, salt) exceed a week's loss, so "maintenance by week" jumps by a factor of several | Trend over the whole cycle; maintenance from average calories and the change in weekly averages |
| 8 | "Average daily loss" | The first-row offset leaks into the calculation | Computed by regression |
| 9 | "Loss percentage" | Hard-coded to 1.0 | Computed from the actual rate |
| 10 | Formula ranges set by hand (for example F2:F22) | When rows are added the formulas silently use incomplete data | Ranges are derived from the cycle dates |
| 11 | Year typos in the dates of several sheets | They break the continuous history | Corrected on import (and reported) |
| 12 | The plan line starts from the starting weight on day 1 | The first week is compared average-to-average, so the plan demands less than the target implies | The plan passes through the target weekly averages |
| 13 | Garmin column: active calories in some places, total expenditure in others | The sheets cannot be compared | Two separate fields; Garmin is calibrated against actual maintenance |

The Müller BMR, deficit and calorie target calculations in the spreadsheet match the book.

## 3. What the spreadsheet lacked and the app adds

1. **Different kinds of weeks within a cycle.** Each of the four weeks is either "deficit" or
   "maintenance" (diet break). Presets: 3 + 1, 4 deficit weeks, 2 + 1 + 1, maintenance.
2. **Weekly achievements** (5 per week, 25 per cycle): Weigh-ins (≥ 6 weigh-ins), Logging
   (≥ 6 days with calories), Calories (average ≤ target + 5%; on maintenance within the ±5% band),
   Protein (≥ 95% of target), Pace (≥ 50% of the weekly goal; on maintenance weight within ±0.5%).
3. **A weekly verdict following the book's rules**: on plan, first-week water, too fast,
   one slow week — hold the plan, "this is not a plateau, it is adherence", plateau — here are the new calories.
4. **Week budget**: how many calories per day are left until the end of the week to hit the target.
5. **Actual maintenance** for every cycle, compared with the formulas and with Garmin.
6. **Forecast**: weight at the end of the cycle by plan and by trend, and the date the goal weight
   is reached at the planned and at the actual rate.
7. **Month summary**: 5 cycle badges ("month on plan" means ≥ 75% of the plan achieved, logging
   completeness, protein, 4 strong weeks) and a suggestion for the next cycle's settings.
8. **Continuous history**: weekly averages for 6 months, a year and all time, and a table of all cycles.

## 4. Limits

The tracker calculates and advises by the rules of a single book; it is not medical advice.
Body fat percentage from home scales is inaccurate — it affects LBM, protein and the Müller
formula — so wherever possible the app relies on actual data (calories and average weight)
rather than on body composition.
