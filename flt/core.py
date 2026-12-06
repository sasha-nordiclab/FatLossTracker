"""Расчётное ядро трекера.

Формулы взяты из книги Layne Norton, Peter Baker «Fat Loss Forever»
(главы 6, 8, 9, 10, 11) и из адаптированной таблицы WeightLossTable.numbers.
Здесь нет ни ввода-вывода, ни веб-сервера: только числа, чтобы всё можно
было проверить тестами (tests/test_core.py).
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from math import sqrt

# --- Константы книги (гл. 6) -------------------------------------------------

KCAL_PER_KG_FAT_TISSUE = 0.87 * 9 * 1000  # жировая ткань = 87 % липидов × 9 ккал/г
KCAL_PER_KG_LEAN_TISSUE = 0.30 * 4 * 1000  # LBM = 30 % белка × 4 ккал/г

ACTIVITY_FACTORS = [
    (1.2, "Сидячий: офис, без тренировок"),
    (1.375, "Лёгкая активность: офис + немного спорта"),
    (1.55, "Умеренная: регулярные тренировки (большинство)"),
    (1.725, "Высокая: тяжёлые тренировки почти каждый день"),
    (1.9, "Экстра: тяжёлые тренировки + физическая работа"),
]

RATE_MIN, RATE_MAX, RATE_HARD_MAX = 0.4, 0.8, 1.0  # % массы тела в неделю
WEEK_MODES = ("cut", "maint")
CYCLE_DAYS = 28
BAND = 0.05  # коридор ±5 % вокруг цели по калориям («Кондиции» из таблицы)
DOW = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


# --- Формулы -----------------------------------------------------------------

def bmr_harris_benedict(sex: str, weight: float, height: float, age: float) -> float:
    """Пересмотренная формула Харриса — Бенедикта (Roza, 1984). sex: 'm' | 'f'."""
    if sex == "m":
        return 88.362 + 13.397 * weight + 4.799 * height - 5.677 * age
    return 447.593 + 9.247 * weight + 3.098 * height - 4.330 * age


def bmr_muller(sex: str, weight: float, bf_pct: float, age: float) -> float:
    """Формула Мюллера: учитывает LBM и жировую массу (предпочтительная в книге)."""
    fm = weight * bf_pct / 100
    lbm = weight - fm
    return 13.587 * lbm + 9.613 * fm + 198 * (1 if sex == "m" else 0) - 3.351 * age + 674


def deficit_factor(fat_fraction: float) -> float:
    """ккал/день дефицита на 1 кг потери веса в неделю (Таблица 2, гл. 6).

    fat_fraction — доля жира в теряемом весе: 0.8 → 930, 0.7 → 834, 0.9 → 1024.
    """
    kcal_per_kg = fat_fraction * KCAL_PER_KG_FAT_TISSUE + (1 - fat_fraction) * KCAL_PER_KG_LEAN_TISSUE
    return kcal_per_kg / 7


def bf_category(sex: str, bf_pct: float) -> str:
    """Категория по Таблице 1 гл. 6. (В Таблице 2 границы чуть другие — 19/20 %
    вместо 22 % для мужчин; примеры в книге считаются по Таблице 1.)"""
    limits = (11, 22, 27) if sex == "m" else (23, 35, 40)
    if bf_pct < limits[0]:
        return "lean"
    if bf_pct <= limits[1]:
        return "normal"
    if bf_pct <= limits[2]:
        return "overweight"
    return "obese"


# Доля жира в теряемом весе: (обычный белок без силовых, +белок ИЛИ +силовые, +белок и силовые)
_FAT_FRACTION = {
    "obese": (0.8, 0.9, 0.9),
    "overweight": (0.7, 0.8, 0.9),
    "normal": (0.6, 0.7, 0.8),
    "lean": (0.5, 0.6, 0.7),
}


def book_fat_fraction(sex: str, bf_pct: float, high_protein: bool = True, resistance: bool = True) -> float:
    return _FAT_FRACTION[bf_category(sex, bf_pct)][int(high_protein) + int(resistance)]


_PROTEIN_TABLE = [  # (возраст до, без дефицита, в дефиците) — г/кг LBM, Таблица 1 гл. 8
    (30, (1.8, 2.0), (2.2, 2.4)),
    (40, (2.0, 2.3), (2.4, 2.8)),
    (50, (2.3, 2.6), (2.8, 3.1)),
    (60, (2.6, 2.9), (3.1, 3.5)),
    (200, (2.9, 3.2), (3.5, 3.8)),
]


def protein_range(age: float, deficit: bool) -> tuple[float, float]:
    for limit, maint, cut in _PROTEIN_TABLE:
        if age <= limit:
            return cut if deficit else maint
    return _PROTEIN_TABLE[-1][2 if deficit else 1]


def macros(kcal: float, protein_g: float, carb_share: float = 0.6) -> dict:
    """Белок фиксирован, остаток калорий делится между У и Ж (гл. 8)."""
    rest = max(kcal - protein_g * 4, 0)
    return {
        "kcal": round(kcal),
        "protein": round(protein_g),
        "carbs": round(rest * carb_share / 4),
        "fat": round(rest * (1 - carb_share) / 9),
        "fiber": (round(kcal / 1000 * 10), round(kcal / 1000 * 15)),
    }


def plateau_adjust(kcal: float, protein_g: float, pct: float) -> float:
    """Снижение углеводов и жиров на pct % при плато; белок не трогаем (гл. 10)."""
    rest = max(kcal - protein_g * 4, 0)
    return protein_g * 4 + rest * (1 - pct / 100)


def maintenance_from_data(avg_kcal: float, kg_per_week: float, factor: float) -> float:
    """«Метод проб и ошибок»: норма = средние калории + дефицит, который объясняет
    фактическое изменение веса. kg_per_week < 0 — вес падал."""
    return avg_kcal - kg_per_week * factor


def weight_to_lose(weight: float, bf_pct: float, bf_target: float, fat_fraction: float) -> float:
    """Сколько кг общего веса надо сбросить до целевого % жира (шаги 1–4, гл. 6)."""
    fat_loss = weight * (bf_pct - bf_target) / 100
    return fat_loss / fat_fraction


# --- Статистика --------------------------------------------------------------

def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def _std(xs):
    if len(xs) < 2:
        return None
    m = _mean(xs)
    return sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def linreg(points):
    """МНК: points = [(x, y)]. Возвращает (slope, intercept, r2) или None."""
    n = len(points)
    if n < 3:
        return None
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    sxx = sum((p[0] - mx) ** 2 for p in points)
    if sxx == 0:
        return None
    sxy = sum((p[0] - mx) * (p[1] - my) for p in points)
    syy = sum((p[1] - my) ** 2 for p in points)
    slope = sxy / sxx
    r2 = (sxy * sxy) / (sxx * syy) if syy else 0.0
    return slope, my - slope * mx, r2


FIELDS = ("weight", "bf", "kcal", "protein", "fat", "carbs", "garmin", "steps")


def window_stats(log: dict, start: date, days: int = 7) -> dict:
    """Средние по окну [start, start+days). log: {'YYYY-MM-DD': {field: число}}."""
    cols = {f: [] for f in FIELDS}
    for i in range(days):
        row = log.get((start + timedelta(days=i)).isoformat())
        if not row:
            continue
        for f in FIELDS:
            v = row.get(f)
            if v is not None:
                cols[f].append(v)
    out = {"n_" + f: len(v) for f, v in cols.items()}
    out.update({"avg_" + f: _mean(v) for f, v in cols.items()})
    out["std_weight"] = _std(cols["weight"])
    return out


def _ru(text: str) -> str:
    """Десятичная запятая и типографский минус в текстах для интерфейса."""
    text = re.sub(r"(?<![\w.])-(?=\d)", "−", text)
    return re.sub(r"(\d)\.(\d)", r"\1,\2", text)


def _r(x, nd=2):
    return None if x is None else round(x, nd)


# --- Анализ цикла ------------------------------------------------------------

def cycle_params(cycle: dict, log: dict, profile: dict) -> dict:
    """Стартовые параметры цикла — аналог таблицы «Параметры»."""
    start = date.fromisoformat(cycle["start"])
    prev = window_stats(log, start - timedelta(days=7))
    manual_w = cycle.get("start_weight")
    manual_bf = cycle.get("start_bf")
    force_manual = cycle.get("start_mode") == "manual"

    if force_manual and manual_w:
        w, src = manual_w, "manual"
    elif prev["n_weight"] >= 3:
        w, src = prev["avg_weight"], "auto"
    elif manual_w:
        w, src = manual_w, "manual"
    else:
        first = [log[d]["weight"] for d in sorted(log)
                 if start.isoformat() <= d < (start + timedelta(days=CYCLE_DAYS)).isoformat()
                 and log[d].get("weight") is not None][:3]
        w, src = (_mean(first), "first_days") if first else (None, "none")
        if manual_bf is None and prev["n_bf"] < 3:
            first_bf = [log[d]["bf"] for d in sorted(log)
                        if start.isoformat() <= d < (start + timedelta(days=CYCLE_DAYS)).isoformat()
                        and log[d].get("bf") is not None][:3]
            manual_bf = _mean(first_bf) if first_bf else None

    if force_manual and manual_bf:
        bf = manual_bf
    elif prev["n_bf"] >= 3:
        bf = prev["avg_bf"]
    else:
        bf = manual_bf

    rate = float(cycle.get("rate_pct") or 0)
    coef = float(cycle.get("coef") or 840)
    maintenance = float(cycle.get("maintenance") or 0)
    kg_week = w * rate / 100 if w else None
    deficit = kg_week * coef if kg_week is not None else None
    target_cut = maintenance - deficit if deficit is not None else None
    lbm = w * (1 - bf / 100) if (w and bf) else None
    per_lbm = float(cycle.get("protein_per_lbm") or 2.4)
    protein = per_lbm * lbm if lbm else (2.0 * w if w else None)

    return {
        "start_weight": _r(w, 2), "start_weight_source": src, "start_bf": _r(bf, 1),
        "lbm": _r(lbm, 1), "rate_pct": rate, "kg_week": _r(kg_week, 3), "coef": coef,
        "maintenance": round(maintenance), "deficit": _r(deficit, 0),
        "target_cut": _r(target_cut, 0), "protein": _r(protein, 0), "protein_per_lbm": per_lbm,
        "prev_week": {"n_weight": prev["n_weight"], "avg_weight": _r(prev["avg_weight"], 2)},
    }


def _week_targets(params: dict, modes: list[str]) -> list[dict]:
    """Цели по неделям: средний вес недели, цель изменения, калории."""
    out = []
    t = params["start_weight"]
    for mode in modes:
        goal = (params["kg_week"] or 0) if mode == "cut" else 0.0
        t = t - goal if t is not None else None
        kcal = params["target_cut"] if mode == "cut" else params["maintenance"]
        out.append({"mode": mode, "goal": goal, "target_avg": t, "target_kcal": kcal})
    return out


def _plan_line(params: dict, targets: list[dict]) -> list:
    """Плановый вес на каждый день. Линия проходит через цели недельных средних
    в серединах недель (день 4 каждой недели) — так план сравним со средними."""
    if params["start_weight"] is None:
        return [None] * CYCLE_DAYS
    line = []
    for d in range(CYCLE_DAYS):
        k, o = divmod(d, 7)
        o -= 3
        if o <= 0:
            slope = -targets[k]["goal"] / 7
        else:
            slope = -targets[min(k + 1, len(targets) - 1)]["goal"] / 7
        line.append(round(targets[k]["target_avg"] + o * slope, 2))
    return line


def _badge(id_, title, ok, detail):
    return {"id": id_, "title": title, "ok": ok, "detail": detail}


def _week_achievements(w: dict, params: dict, closed: bool) -> list[dict]:
    mode = w["mode"]
    out = []
    n_w, n_k = w["n_weight"], w["n_kcal"]
    out.append(_badge("weigh", "Весы", True if n_w >= 6 else (False if closed else None),
                      f"{n_w} из 7 взвешиваний (нужно 6)"))
    out.append(_badge("log", "Учёт", True if n_k >= 6 else (False if closed else None),
                      f"{n_k} из 7 дней с калориями (нужно 6)"))

    tk = w["target_kcal"]
    if w["avg_kcal"] is None or tk is None:
        ok, detail = (False if closed else None), "нет данных по калориям"
    else:
        hi = tk * (1 + BAND)
        if mode == "cut":
            good = w["avg_kcal"] <= hi
            detail = f"среднее {w['avg_kcal']:.0f} при цели ≤ {hi:.0f}"
        else:
            lo = tk * (1 - BAND)
            good = lo <= w["avg_kcal"] <= hi
            detail = f"среднее {w['avg_kcal']:.0f} при коридоре {lo:.0f}–{hi:.0f}"
        ok = (good and n_k >= 5) if closed else None
    out.append(_badge("kcal", "Калории", ok, detail))

    tp = params["protein"]
    if w["avg_protein"] is None or tp is None:
        ok, detail = (False if closed else None), "нет данных по белку"
    else:
        ok = (w["avg_protein"] >= 0.95 * tp and w["n_protein"] >= 5) if closed else None
        detail = f"среднее {w['avg_protein']:.0f} г при цели {tp:.0f} г"
    out.append(_badge("protein", "Белок", ok, detail))

    if w.get("baseline"):
        ok, detail = None, "точка отсчёта: за прошлую неделю нет данных, сравнение начнётся со следующей"
    elif w["delta"] is None:
        ok, detail = (False if closed else None), "нужно ≥ 3 взвешиваний на этой и прошлой неделе"
    elif mode == "cut":
        goal = w["goal"]
        good = goal > 0 and -w["delta"] >= 0.5 * goal
        ok = good if closed else None
        detail = f"{w['delta']:+.2f} кг при цели −{goal:.2f} (зачёт от 50 %)"
    else:
        tol = 0.005 * (w["avg_weight"] or 0)
        ok = (abs(w["delta"]) <= tol) if closed else None
        detail = f"{w['delta']:+.2f} кг при коридоре ±{tol:.2f}"
    out.append(_badge("pace", "Темп" if mode == "cut" else "Стабильность", ok, detail))
    return out


def _week_verdict(k: int, weeks: list[dict], params: dict, closed: bool) -> dict:
    """Решение по итогам недели — логика чек-ина из гл. 10."""
    w = weeks[k]
    if not closed:
        return {"level": "pending", "text": "Неделя идёт — выводы после её закрытия."}
    if w.get("baseline"):
        return {"level": "nodata", "text": "Точка отсчёта: за неделю до цикла нет взвешиваний, поэтому сравнивать пока не с чем. Выводы — со следующей недели."}
    if w["delta"] is None or w["avg_weight"] is None:
        return {"level": "nodata", "text": "Мало взвешиваний для вывода (нужно ≥ 3 в неделю, лучше каждый день)."}
    coef = params["coef"]
    prev_avg = w["avg_weight"] - w["delta"]
    pct = w["delta"] / prev_avg * 100

    if w["mode"] == "maint":
        if abs(pct) <= 0.5:
            return {"level": "good", "text": "Вес стабилен — норма калорий подтверждается."}
        shift = abs(w["delta"]) * coef
        if pct > 0:
            after_cut = k > 0 and weeks[k - 1]["mode"] == "cut"
            extra = " В первую неделю после дефицита часть прибавки — вода и гликоген." if after_cut else ""
            return {"level": "warn", "text": f"Вес вырос на {w['delta']:+.2f} кг: норма может быть завышена примерно на {shift:.0f} ккал.{extra}"}
        return {"level": "warn", "text": f"Вес падает и на поддержании ({w['delta']:+.2f} кг): норма занижена примерно на {shift:.0f} ккал."}

    goal = w["goal"]
    ratio = (-w["delta"] / goal) if goal else 0
    tk = w["target_kcal"]
    adherent = w["avg_kcal"] is not None and tk is not None and w["avg_kcal"] <= tk * (1 + BAND) and w["n_kcal"] >= 5
    first_cut_week = k == 0 or weeks[k - 1]["mode"] != "cut"
    prev = weeks[k - 1] if k > 0 else None

    if -pct > RATE_HARD_MAX:
        if first_cut_week:
            return {"level": "good", "text": f"{w['delta']:+.2f} кг ({pct:+.1f} %) — в первую неделю дефицита уходит много воды. Ничего не менять."}
        prev_first = k == 1 or (k > 1 and weeks[k - 2]["mode"] != "cut")
        if (prev and prev["mode"] == "cut" and not prev_first and prev["delta"] is not None and prev["avg_weight"]
                and -prev["delta"] / (prev["avg_weight"] - prev["delta"]) * 100 > RATE_HARD_MAX):
            return {"level": "warn", "text": f"Вторую неделю подряд быстрее 1 % в неделю ({pct:+.1f} %): растёт риск потери мышц. Стоит добавить калорий."}
        return {"level": "good", "text": f"{w['delta']:+.2f} кг ({pct:+.1f} %) — быстрее 1 %. Одна неделя не повод менять план, наблюдаем."}
    if ratio >= 0.5:
        return {"level": "good", "text": f"{w['delta']:+.2f} кг — это {ratio * 100:.0f} % недельной цели. По плану, ничего не менять."}
    if not adherent:
        if w["avg_kcal"] is None or tk is None:
            return {"level": "warn", "text": "Темп ниже 50 % цели, а калории не записаны — сначала наладить учёт."}
        return {"level": "warn", "text": f"Темп ниже 50 % цели, но средние {w['avg_kcal']:.0f} ккал при цели {tk:.0f} ({(w['avg_kcal'] / tk - 1) * 100:+.0f} %). Это не плато, а соблюдение: сначала вернуться в коридор."}
    prev_slow = (prev is not None and prev["mode"] == "cut" and prev["delta"] is not None
                 and prev["goal"] and -prev["delta"] < 0.5 * prev["goal"])
    if prev_slow and params["protein"]:
        new5 = plateau_adjust(tk, params["protein"], 5)
        new10 = plateau_adjust(tk, params["protein"], 10)
        return {"level": "plateau", "text": f"Плато: две недели подряд меньше 50 % цели при соблюдении калорий. Снизить углеводы и жиры на 5 % → {new5:.0f} ккал (если не сработает — 10 % → {new10:.0f}) и/или добавить 5–10 % активности. Белок не трогать. Сначала исключить недосып, стресс, болезнь."}
    return {"level": "hold", "text": f"{w['delta']:+.2f} кг — меньше 50 % цели, но одна неделя может быть колебанием воды. Ждать следующего чек-ина, план не менять."}


def analyze_cycle(cycle: dict, log: dict, profile: dict, today: date | None = None) -> dict:
    today = today or date.today()
    start = date.fromisoformat(cycle["start"])
    end = start + timedelta(days=CYCLE_DAYS - 1)
    modes = list(cycle.get("weeks") or ["cut"] * 4)
    params = cycle_params(cycle, log, profile)
    targets = _week_targets(params, modes)
    plan = _plan_line(params, targets)

    # --- недели ---
    weeks = []
    prev_avg = params["start_weight"] if params["start_weight_source"] in ("auto", "manual") else None
    for k in range(4):
        ws = start + timedelta(days=7 * k)
        st = window_stats(log, ws)
        avg = st["avg_weight"] if st["n_weight"] >= 3 else None
        delta = avg - prev_avg if (avg is not None and prev_avg is not None) else None
        w = {
            "index": k + 1, "mode": modes[k], "start": ws.isoformat(),
            "end": (ws + timedelta(days=6)).isoformat(),
            "goal": targets[k]["goal"], "target_avg": _r(targets[k]["target_avg"], 2),
            "target_kcal": targets[k]["target_kcal"],
            "avg_weight": avg, "delta": delta,
            **{key: st[key] for key in ("n_weight", "n_kcal", "n_protein", "std_weight", "avg_bf", "avg_kcal",
                                         "avg_protein", "avg_fat", "avg_carbs", "avg_garmin", "avg_steps")},
        }
        w["delta_pct"] = delta / prev_avg * 100 if delta is not None else None
        w["baseline"] = avg is not None and prev_avg is None  # не с чем сравнить: точка отсчёта
        weeks.append(w)
        if avg is not None:
            prev_avg = avg
    for k, w in enumerate(weeks):
        closed = date.fromisoformat(w["end"]) < today
        w["closed"] = closed
        w["current"] = date.fromisoformat(w["start"]) <= today <= date.fromisoformat(w["end"])
        w["achievements"] = _week_achievements(w, params, closed)
        w["verdict"] = _week_verdict(k, weeks, params, closed)
        w["earned"] = sum(1 for a in w["achievements"] if a["ok"])
        # бюджет недели: сколько калорий осталось на оставшиеся дни (гл. 10, «Oops, I screwed up»)
        w["budget"] = None
        if w["current"] and w["target_kcal"]:
            eaten, left_days = 0.0, 0
            for i in range(7):
                d = date.fromisoformat(w["start"]) + timedelta(days=i)
                v = (log.get(d.isoformat()) or {}).get("kcal")
                if v is not None:
                    eaten += v
                elif d >= today:
                    left_days += 1
            total = w["target_kcal"] * 7
            w["budget"] = {"total": round(total), "eaten": round(eaten), "left": round(total - eaten),
                           "left_days": left_days,
                           "per_day": round((total - eaten) / left_days) if left_days else None}

    # --- дни ---
    days = []
    prev_weight = None
    for d in range(CYCLE_DAYS):
        dt = start + timedelta(days=d)
        row = log.get(dt.isoformat()) or {}
        k = d // 7
        tk = targets[k]["target_kcal"]
        kcal = row.get("kcal")
        if kcal is None or tk is None:
            ks = None
        elif kcal <= tk * (1 + BAND):
            ks = "ok"
        elif modes[k] == "cut" and kcal <= params["maintenance"]:
            ks = "warn"
        else:
            ks = "over"
        p = row.get("protein")
        ps = None if (p is None or not params["protein"]) else ("ok" if p >= 0.95 * params["protein"] else "low")
        wgt = row.get("weight")
        days.append({
            "date": dt.isoformat(), "dow": DOW[dt.weekday()], "week": k + 1, "mode": modes[k],
            **{f: row.get(f) for f in FIELDS}, "note": row.get("note") or "",
            "delta": _r(wgt - prev_weight, 2) if (wgt is not None and prev_weight is not None) else None,
            "plan": plan[d], "target_kcal": _r(tk, 0), "kcal_status": ks, "protein_status": ps,
            "future": dt > today,
        })
        if wgt is not None:
            prev_weight = wgt

    # --- тренд, фактическая норма, прогноз ---
    pts = [(i, d["weight"]) for i, d in enumerate(days) if d["weight"] is not None]
    kcals = [d["kcal"] for d in days if d["kcal"] is not None]
    garmins = [d["garmin"] for d in days if d["garmin"] is not None]
    trend = None
    reg = linreg(pts) if len(pts) >= 7 and (pts[-1][0] - pts[0][0]) >= 9 else None
    if reg:
        slope, icpt, r2 = reg
        mean_w = _mean([p[1] for p in pts])
        trend = {"slope_day": slope, "intercept": icpt, "r2": _r(r2, 2), "n": len(pts),
                 "kg_week": _r(slope * 7, 3), "pct_week": _r(slope * 7 / mean_w * 100, 2),
                 "x0": pts[0][0], "x1": pts[-1][0]}

    tdee = {"avg_kcal": _r(_mean(kcals), 0), "n_kcal": len(kcals), "by_trend": None, "by_avg": None,
            "garmin_avg": _r(_mean(garmins), 0), "garmin_ratio": None, "reliable": False}
    coef = params["coef"]
    if trend and len(kcals) >= 10:
        tdee["by_trend"] = round(maintenance_from_data(_mean(kcals), trend["slope_day"] * 7, coef))
        tdee["reliable"] = len(pts) >= 14 and len(kcals) >= 14
    done = [w for w in weeks if w["avg_weight"] is not None and w["closed"]]
    if done and params["start_weight"] and params["start_weight_source"] in ("auto", "manual"):
        last = done[-1]
        n = last["index"]
        kc = [d["kcal"] for d in days[: 7 * n] if d["kcal"] is not None]
        if len(kc) >= 5 * n:
            rate = (last["avg_weight"] - params["start_weight"]) / n
            tdee["by_avg"] = round(maintenance_from_data(_mean(kc), rate, coef))
            tdee["by_avg_weeks"] = n
    best = tdee["by_trend"] or tdee["by_avg"]
    if best and garmins and len(garmins) >= 10:
        tdee["garmin_ratio"] = _r(_mean(garmins) / best, 2)
    tdee["best"] = best

    forecast = {"end_plan": _r(targets[-1]["target_avg"], 2), "end_trend": None,
                "goal_weight": profile.get("goal_weight"), "plan": None, "fact": None, "now": None}
    if trend:
        forecast["end_trend"] = _r(trend["intercept"] + trend["slope_day"] * 24, 2)
    with_avg = [w for w in weeks if w["avg_weight"] is not None]
    now_w = with_avg[-1]["avg_weight"] if with_avg else params["start_weight"]
    now_date = date.fromisoformat(with_avg[-1]["start"]) + timedelta(days=3) if with_avg else start
    forecast["now"] = _r(now_w, 2)
    goal = profile.get("goal_weight")
    if goal and now_w:
        to_go = now_w - goal
        forecast["to_go"] = _r(to_go, 2)
        cut_share = modes.count("cut") / 4
        plan_rate = (params["kg_week"] or 0) * cut_share
        if to_go > 0 and plan_rate > 0:
            wk = to_go / plan_rate
            forecast["plan"] = {"kg_week": _r(plan_rate, 2), "weeks": _r(wk, 1),
                                "date": (now_date + timedelta(days=round(wk * 7))).isoformat()}
        if to_go > 0 and trend and trend["slope_day"] < -1e-4:
            wk = to_go / (-trend["slope_day"] * 7)
            if wk < 520:
                forecast["fact"] = {"kg_week": _r(-trend["slope_day"] * 7, 2), "weeks": _r(wk, 1),
                                    "date": (now_date + timedelta(days=round(wk * 7))).isoformat()}
    if best and params["target_cut"]:
        forecast["at_target"] = _r((best - params["target_cut"]) / coef, 2)  # кг/нед, если держать цель

    # --- итоги цикла ---
    total_goal = sum(t["goal"] for t in targets)
    last_avg = with_avg[-1]["avg_weight"] if with_avg else None
    change = (last_avg - params["start_weight"]) if (last_avg is not None and params["start_weight"]) else None
    all_closed = all(w["closed"] for w in weeks)
    n_weights = sum(w["n_weight"] for w in weeks)
    n_kcal = sum(w["n_kcal"] for w in weeks)
    prots = [d["protein"] for d in days if d["protein"] is not None]

    def fin(cond):
        return cond if all_closed else (True if cond else None)

    if total_goal > 0:
        month_ok = change is not None and -change >= 0.75 * total_goal
        month_detail = (f"{change:+.2f} кг при плане −{total_goal:.2f} (зачёт от 75 %)" if change is not None
                        else f"план −{total_goal:.2f} кг за цикл")
    else:
        month_ok = change is not None and abs(change) <= 0.01 * params["start_weight"]
        month_detail = f"{change:+.2f} кг при коридоре ±1 %" if change is not None else "удержать вес в коридоре ±1 %"
    cycle_badges = [
        _badge("month", "Месяц в плане", (month_ok if all_closed else None), month_detail),
        _badge("weigh_all", "Каждое утро", fin(n_weights >= 26), f"{n_weights} из 28 взвешиваний (нужно 26)"),
        _badge("log_all", "Полный учёт", fin(n_kcal >= 26), f"{n_kcal} из 28 дней с калориями (нужно 26)"),
        _badge("protein_all", "Белок за месяц",
               (bool(prots) and params["protein"] is not None and _mean(prots) >= 0.95 * params["protein"]) if all_closed else None,
               (f"среднее {_mean(prots):.0f} г при цели {params['protein']:.0f} г" if prots and params["protein"] else "нет данных")),
        _badge("streak", "4 сильные недели", (all(w["earned"] >= 4 for w in weeks) if all_closed else None),
               f"недель с 4+ ачивками: {sum(1 for w in weeks if w['earned'] >= 4)} из 4"),
    ]
    earned = sum(w["earned"] for w in weeks) + sum(1 for b in cycle_badges if b["ok"])

    summary = {
        "start_weight": params["start_weight"], "last_avg": _r(last_avg, 2), "change": _r(change, 2),
        "total_goal": _r(total_goal, 2), "avg_kcal": tdee["avg_kcal"], "n_weights": n_weights, "n_kcal": n_kcal,
        "avg_protein": _r(_mean(prots), 0), "earned": earned, "possible": 25, "closed": all_closed,
        "active": start <= today <= end,
    }

    for w in weeks:
        for key in ("avg_weight", "delta", "std_weight", "delta_pct"):
            w[key] = _r(w[key], 2)
        for key in ("avg_kcal", "avg_protein", "avg_fat", "avg_carbs", "avg_garmin", "avg_steps", "target_kcal"):
            w[key] = _r(w[key], 0)
        w["avg_bf"] = _r(w["avg_bf"], 1)
        w["goal"] = _r(w["goal"], 2)

    advice = next_cycle_advice(params, tdee, summary, profile, today)
    for item in ([w["verdict"] for w in weeks] + advice):
        item["text"] = _ru(item["text"])
    for b in [a for w in weeks for a in w["achievements"]] + cycle_badges:
        b["detail"] = _ru(b["detail"])

    return {
        "cycle": cycle, "start": start.isoformat(), "end": end.isoformat(), "today": today.isoformat(),
        "params": params, "weeks": weeks, "days": days, "trend": trend, "tdee": tdee,
        "forecast": forecast, "badges": cycle_badges, "summary": summary,
        "advice": advice,
    }


def predicted_maintenance(profile: dict, weight: float, bf: float | None, today: date) -> dict:
    age = today.year - int(profile.get("birth_year") or (today.year - 35))
    sex = profile.get("sex") or "m"
    act = float(profile.get("activity") or 1.55)
    out = {"age": age, "activity": act, "muller": None, "hb": None}
    if weight and profile.get("height"):
        out["hb_bmr"] = round(bmr_harris_benedict(sex, weight, float(profile["height"]), age))
        out["hb"] = round(out["hb_bmr"] * act)
    if weight and bf:
        out["muller_bmr"] = round(bmr_muller(sex, weight, bf, age))
        out["muller"] = round(out["muller_bmr"] * act)
    return out


def next_cycle_advice(params: dict, tdee: dict, summary: dict, profile: dict, today: date) -> list[dict]:
    """Подсказки к следующему циклу (гл. 6, 9, 11)."""
    tips = []
    best = tdee.get("best")
    w = summary.get("last_avg") or params.get("start_weight")
    bf = params.get("start_bf")
    if best:
        diff = best - params["maintenance"]
        note = "" if tdee.get("reliable") else " Данных пока мало — оценка грубая."
        if abs(diff) > 100:
            tips.append({"level": "info", "text": f"Фактическая норма по данным цикла ≈ {best} ккал, в параметрах — {params['maintenance']} ({diff:+.0f}). Для следующего цикла стоит взять {round(best / 10) * 10}.{note}"})
        else:
            tips.append({"level": "good", "text": f"Норма {params['maintenance']} ккал подтверждается данными (факт ≈ {best}).{note}"})
    if params["rate_pct"] > RATE_HARD_MAX + 1e-9:
        tips.append({"level": "warn", "text": f"Темп {params['rate_pct']:g} % в неделю выше максимума книги (1 %). Рекомендуемый коридор — 0,4–0,8 %."})
    elif params["rate_pct"] > RATE_MAX + 1e-9:
        tips.append({"level": "info", "text": f"Темп {params['rate_pct']:g} % — у верхней границы: книга рекомендует 0,4–0,8 %, а 1 % называет абсолютным максимумом."})
    elif 0 < params["rate_pct"] < RATE_MIN - 1e-9:
        tips.append({"level": "info", "text": f"Темп {params['rate_pct']:g} % ниже 0,4 %: такой дефицит может не выйти из «коридора поддержания», и вес не сдвинется."})
    if w:
        pred = predicted_maintenance(profile, w, bf, today)
        ref = pred.get("muller") or pred.get("hb")
        cur = best or params["maintenance"]
        lbm = params.get("lbm")
        if ref and cur < 0.75 * ref:
            tips.append({"level": "warn", "text": f"Норма {cur} ккал — меньше 75 % расчётной ({ref}). По книге в такой ситуации дефицит не начинают: сначала реверс-диета."})
        elif lbm and cur < 25 * lbm:
            tips.append({"level": "warn", "text": f"Норма {cur} ккал ниже 25 ккал на кг LBM ({25 * lbm:.0f}). Запаса для дефицита почти нет — лучше реверс-диета."})
        if profile.get("birth_year"):
            lo, hi = protein_range(pred["age"], deficit=True)
            if params["protein_per_lbm"] < lo - 1e-9:
                tips.append({"level": "info", "text": f"Белок {params['protein_per_lbm']:g} г/кг LBM ниже диапазона книги для возраста {pred['age']} в дефиците: {lo:g}–{hi:g} г/кг LBM."})
    return tips


def suggest_cycle(log: dict, cycles: list[dict], profile: dict, today: date) -> dict:
    """Параметры по умолчанию для нового цикла."""
    last = max(cycles, key=lambda c: c["start"]) if cycles else None
    start = today - timedelta(days=today.weekday())  # понедельник текущей недели
    if today.weekday() >= 3:  # с четверга — уже следующий понедельник
        start += timedelta(days=7)
    if last:
        nxt = date.fromisoformat(last["start"]) + timedelta(days=CYCLE_DAYS)
        if abs((nxt - today).days) <= 10:
            start = nxt
        elif date.fromisoformat(last["start"]) >= start:
            start = nxt
    prev = window_stats(log, start - timedelta(days=7))
    w = prev["avg_weight"] if prev["n_weight"] >= 3 else None
    bf = prev["avg_bf"] if prev["n_bf"] >= 3 else None
    # последнее известное значение годится как стартовое, только если оно свежее (≤ 14 дней)
    last_w = last_bf = None
    fresh_from = (start - timedelta(days=14)).isoformat()
    for d in sorted(log, reverse=True):
        if d < fresh_from:
            break
        if last_w is None and log[d].get("weight") is not None:
            last_w = log[d]["weight"]
        if last_bf is None and log[d].get("bf") is not None:
            last_bf = log[d]["bf"]
        if last_w is not None and last_bf is not None:
            break
    any_w = any_bf = None  # для оценки нормы по формулам подойдёт и давнее значение
    for d in sorted(log, reverse=True):
        if any_w is None and log[d].get("weight") is not None:
            any_w = log[d]["weight"]
        if any_bf is None and log[d].get("bf") is not None:
            any_bf = log[d]["bf"]
        if any_w is not None and any_bf is not None:
            break
    options = []
    if last:
        a = analyze_cycle(last, log, profile, today)
        gap = (start - date.fromisoformat(a["end"])).days
        if a["tdee"]["best"] and gap <= 21:
            options.append({"id": "fact", "label": "Факт прошлого цикла", "kcal": round(a["tdee"]["best"] / 10) * 10})
        options.append({"id": "prev", "label": "Норма прошлого цикла", "kcal": a["params"]["maintenance"]})
    pred = predicted_maintenance(profile, w or any_w, bf or any_bf, today) if (w or any_w) else {}
    if pred.get("muller"):
        options.append({"id": "muller", "label": "Мюллер × активность", "kcal": round(pred["muller"] / 10) * 10})
    if pred.get("hb"):
        options.append({"id": "hb", "label": "Харрис — Бенедикт × активность", "kcal": round(pred["hb"] / 10) * 10})
    age = pred.get("age") or 35
    return {
        "start": start.isoformat(), "auto_weight": _r(w, 2), "auto_bf": _r(bf, 1),
        "last_weight": last_w, "last_bf": last_bf,
        "maintenance_options": options,
        "defaults": {
            "weeks": ["cut", "cut", "cut", "maint"], "rate_pct": 0.7,
            "maintenance": options[0]["kcal"] if options else None,
            "coef": (last or {}).get("coef"),
            "protein_per_lbm": max((last or {}).get("protein_per_lbm", 0), protein_range(age, True)[0]),
        },
        "protein_range": protein_range(age, True),
        "has_history": bool(last),
    }


def calculator(inp: dict) -> dict:
    """Стартовые расчёты — аналог листа «Расчеты» (гл. 6 и 8)."""
    sex = inp.get("sex") or "m"
    w = float(inp["weight"])
    h = float(inp.get("height") or 0)
    age = float(inp.get("age") or 35)
    bf = float(inp["bf"]) if inp.get("bf") else None
    act = float(inp.get("activity") or 1.55)
    rate = float(inp.get("rate_pct") or 0.7)
    out = {"hb_bmr": round(bmr_harris_benedict(sex, w, h, age)) if h else None}
    out["hb"] = round(out["hb_bmr"] * act) if out["hb_bmr"] else None
    out["muller_bmr"] = round(bmr_muller(sex, w, bf, age)) if bf else None
    out["muller"] = round(out["muller_bmr"] * act) if bf else None
    maintenance = float(inp.get("maintenance") or out["muller"] or out["hb"] or 0)
    frac = float(inp["fat_fraction"]) if inp.get("fat_fraction") else (book_fat_fraction(sex, bf) if bf else 0.7)
    coef = float(inp["coef"]) if inp.get("coef") else deficit_factor(frac)
    kg = w * rate / 100
    deficit = kg * coef
    lbm = w * (1 - bf / 100) if bf else None
    lo, hi = protein_range(age, True)
    per_lbm = float(inp.get("protein_per_lbm") or lo)
    protein = per_lbm * lbm if lbm else 2.0 * w
    target = maintenance - deficit
    out.update({
        "maintenance": round(maintenance), "category": bf_category(sex, bf) if bf else None,
        "book_fat_fraction": book_fat_fraction(sex, bf) if bf else None,
        "book_coef": round(deficit_factor(book_fat_fraction(sex, bf))) if bf else None,
        "fat_fraction": frac, "coef": round(coef), "kg_week": round(kg, 2), "deficit": round(deficit),
        "target": round(target), "lbm": _r(lbm, 1), "fm": _r(w - lbm, 1) if lbm else None,
        "fat_loss_week": round(kg * frac, 2), "lbm_loss_week": round(kg * (1 - frac), 2),
        "protein_range": [lo, hi], "protein_range_maint": list(protein_range(age, False)),
        "macros_cut": macros(target, protein, float(inp.get("carb_share") or 0.6)),
        "macros_maint": macros(maintenance, protein, float(inp.get("carb_share") or 0.6)),
        "band": [round(target * (1 - BAND)), round(target * (1 + BAND))],
        "refeed_low": round((target * 7 - maintenance * 2) / 5),
        "min_maintenance_lbm": round(25 * lbm) if lbm else None,
    })
    if bf and inp.get("goal_bf"):
        total = weight_to_lose(w, bf, float(inp["goal_bf"]), frac)
        out["goal"] = {"kg": round(total, 1), "weight": round(w - total, 1), "weeks": round(total / kg, 1) if kg else None}
    elif inp.get("goal_weight"):
        total = w - float(inp["goal_weight"])
        out["goal"] = {"kg": round(total, 1), "weight": float(inp["goal_weight"]), "weeks": round(total / kg, 1) if kg > 0 else None}
    return out
