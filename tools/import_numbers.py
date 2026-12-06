#!/usr/bin/env python3
"""Разовый импорт истории из WeightLossTable.numbers в папку данных приложения
(~/Library/Application Support/Fat Loss Tracker или FLT_DATA_DIR).

Файл Numbers только читается. Нужен пакет numbers-parser (в само приложение он не входит):

    python3 -m venv .venv && .venv/bin/pip install numbers-parser
    .venv/bin/python tools/import_numbers.py "/путь/к/WeightLossTable.numbers"

Листы циклов (таблица «Table 1-1») становятся циклами, сводные листы («all …»)
только заполняют дни и поля, которых нет в листах циклов. Уже существующие
значения в log.csv не перезаписываются (если не указать --overwrite).
"""
from __future__ import annotations

import argparse
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flt import store  # noqa: E402

HEADERS = {
    "вес": "weight", "weight": "weight",
    "процент жира": "bf",
    "калорий съедено": "kcal", "calories": "kcal",
    "белки": "protein", "жиры": "fat", "углеводы": "carbs",
    "шаги": "steps", "шагов": "steps", "steps": "steps",
    "calories garmin": "garmin",
    "active garmin": "garmin_active", "active": "garmin_active",
    "garmin active": "garmin_active", "activity": "garmin_active",
}
SANE = {"weight": (50, 130), "bf": (5, 50), "kcal": (500, 8000), "protein": (1, 500), "fat": (1, 500),
        "carbs": (1, 1200), "steps": (1, 80000), "garmin": (1200, 8000), "garmin_active": (1, 4000)}


def num(cell):
    v = cell.value
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def read_daily(table, shift_years=0):
    """Возвращает {iso-дата: {поле: значение}} из дневной таблицы."""
    cols = {}
    for c in range(table.num_cols):
        h = str(table.cell(0, c).value or "").strip().lower()
        if h in HEADERS and HEADERS[h] not in cols:
            cols[HEADERS[h]] = c
    if "weight" not in cols and table.num_cols >= 2:  # лист без заголовков: дата, вес
        cols = {"weight": 1}
    out = {}
    for r in range(1, table.num_rows):
        d = table.cell(r, 0).value
        if not hasattr(d, "year"):
            continue
        d = date(d.year + shift_years, d.month, d.day)
        rec = {}
        for f, c in cols.items():
            v = num(table.cell(r, c))
            if v is None:
                continue
            if f == "bf" and v <= 1:
                v *= 100
            lo, hi = SANE[f]
            if lo <= v <= hi:
                rec[f] = round(v, 2)
        if rec:
            out[d.isoformat()] = rec
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("numbers_file")
    ap.add_argument("--overwrite", action="store_true", help="перезаписывать значения, уже имеющиеся в log.csv")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    try:
        from numbers_parser import Document
    except ImportError:
        sys.exit("Нужен пакет numbers-parser:  pip install numbers-parser")

    doc = Document(args.numbers_file)
    cycle_days, extra_days, cycles, notes = {}, {}, [], []
    prev_start = None
    for sheet in doc.sheets:
        tables = {t.name: t for t in sheet.tables}
        daily = tables.get("Table 1-1")
        if daily is not None and "Параметры" in tables and daily.num_rows < 40:
            first = next((daily.cell(r, 0).value for r in range(1, daily.num_rows) if hasattr(daily.cell(r, 0).value, "year")), None)
            if first is None:
                continue
            start = date(first.year, first.month, first.day)
            shift = 0
            if prev_start and start < prev_start:  # опечатка в годе: лист идёт позже, а дата раньше
                shift = 1
                start = date(start.year + 1, start.month, start.day)
                notes.append(f"лист «{sheet.name}»: год в датах исправлен на {start.year}")
            prev_start = start
            days = read_daily(daily, shift)
            for d, rec in days.items():
                cycle_days.setdefault(d, {}).update(rec)

            p = tables["Параметры"]
            hdr = [str(p.cell(0, c).value or "") for c in range(p.num_cols)]
            row = [num(p.cell(1, c)) for c in range(p.num_cols)]

            def by(name):
                for h, v in zip(hdr, row):
                    if name.lower() in h.lower():
                        return v
                return None

            maintenance = by("Нейтральный баланс") or by("Целевые калории")
            rate = by("Процент веса в неделю")
            bf = by("Средний процент жира")
            coef = by("Коэффициент дефицита") or 840
            sw = by("Средний вес")
            if not maintenance or len(days) < 7:
                notes.append(f"лист «{sheet.name}»: пропущен как цикл (нет параметров или данных)")
                continue
            cycles.append({
                "id": start.isoformat(), "start": start.isoformat(), "weeks": ["cut"] * 4,
                "rate_pct": round((rate or 0.01) * 100, 2), "maintenance": round(maintenance),
                "coef": round(coef), "protein_per_lbm": 2.3,
                "start_weight": round(sw, 2) if sw and 50 <= sw <= 130 else None,
                "start_bf": round(bf * 100, 1) if bf and bf <= 1 else None,
                "start_mode": "auto", "imported": True, "note": f"Импорт из Numbers, лист «{sheet.name}»",
            })
        else:
            for t in sheet.tables:
                if t.num_rows > 40:
                    for d, rec in read_daily(t).items():
                        tgt = extra_days.setdefault(d, {})
                        for f, v in rec.items():
                            tgt.setdefault(f, v)

    # «Active Garmin» в части листов — активные калории, в новых — общий расход: делим по медиане
    for name in ("garmin_active",):
        vals = [r[name] for r in cycle_days.values() if name in r]
        if vals:
            notes.append(f"Garmin: активные калории — {len(vals)} дней (медиана {statistics.median(vals):.0f})")

    merged = {}
    for d in sorted(set(cycle_days) | set(extra_days)):
        rec = dict(extra_days.get(d, {}))
        rec.update(cycle_days.get(d, {}))
        merged[d] = rec

    # пересекающиеся циклы (после исправления дат) убираем — остаётся более ранний лист
    cycles.sort(key=lambda c: c["start"])
    kept = []
    for c in cycles:
        if kept and (date.fromisoformat(c["start"]) - date.fromisoformat(kept[-1]["start"])).days < 28:
            notes.append(f"цикл {c['start']} пересекается с {kept[-1]['start']} — не создан (данные дней сохранены)")
            continue
        kept.append(c)

    log = store.load_log()
    added = changed = 0
    for d, rec in merged.items():
        cur = log.setdefault(d, {})
        for f, v in rec.items():
            if f not in cur:
                cur[f] = v
                added += 1
            elif args.overwrite and cur[f] != v:
                cur[f] = v
                changed += 1
    settings = store.load_settings()
    have = {c["id"] for c in settings["cycles"]}
    new_cycles = [c for c in kept if c["id"] not in have]
    settings["cycles"].extend(new_cycles)

    print(f"Дней в файле Numbers: {len(merged)} ({min(merged)} … {max(merged)})")
    print(f"Новых значений: {added}, перезаписано: {changed}, новых циклов: {len(new_cycles)}")
    for n in notes:
        print("  ·", n)
    if args.dry_run:
        print("Пробный запуск: ничего не записано.")
        return
    store.save_log(log)
    store.save_settings(settings)
    print(f"Записано: {store.LOG_FILE} и {store.SETTINGS_FILE}")


if __name__ == "__main__":
    main()
