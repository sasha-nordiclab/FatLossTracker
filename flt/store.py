"""Storage: the daily log as CSV (opens in Numbers or Excel), settings and cycles as JSON."""
from __future__ import annotations

import csv
import io
import json
import os
import shutil
import threading
from datetime import date
from pathlib import Path

APP_NAME = "Fat Loss Tracker"
# Each user's data lives in their home folder, separate from the program:
# the app can be handed to other people and the project holds no personal records.
DATA = Path(os.environ.get("FLT_DATA_DIR") or Path.home() / "Library" / "Application Support" / APP_NAME)
LOG_FILE = DATA / "log.csv"
SETTINGS_FILE = DATA / "settings.json"
BACKUPS = DATA / "backups"

NUMERIC = ("weight", "bf", "kcal", "protein", "fat", "carbs", "garmin", "garmin_active", "steps")
COLUMNS = ("date",) + NUMERIC + ("note",)
LIMITS = {"weight": (30, 250), "bf": (3, 60), "kcal": (0, 10000), "protein": (0, 600), "fat": (0, 600),
          "carbs": (0, 1500), "garmin": (0, 10000), "garmin_active": (0, 10000), "steps": (0, 100000)}

LABELS = {"weight": "Weight", "bf": "Body fat %", "kcal": "kcal", "protein": "Protein", "fat": "Fat", "carbs": "Carbs",
          "garmin": "Garmin", "garmin_active": "Garmin (active)", "steps": "Steps"}

DEFAULT_PROFILE = {"sex": "m", "birth_year": None, "height": None, "activity": 1.55,
                   "goal_weight": None, "carb_share": 0.6}

_lock = threading.RLock()


class DataError(ValueError):
    """A data file exists but cannot be read safely. Raised instead of returning partial or
    empty data, so that the next save cannot overwrite the user's file."""


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _backup_once_a_day() -> None:
    if not LOG_FILE.exists():
        return
    BACKUPS.mkdir(parents=True, exist_ok=True)
    target = BACKUPS / f"log-{date.today().isoformat()}.csv"
    if not target.exists():
        shutil.copy2(LOG_FILE, target)
        for old in sorted(BACKUPS.glob("log-*.csv"))[:-14]:
            old.unlink()


def load_log() -> dict:
    with _lock:
        if not LOG_FILE.exists():
            return {}
        # A spreadsheet app may re-save the file with a byte-order mark or, in locales with a
        # decimal comma, with ";" between columns. Both are read; anything else is refused.
        try:
            text = LOG_FILE.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            raise DataError(f"{LOG_FILE.name} is not UTF-8 text. It was not changed. Re-save it as "
                            f"“CSV UTF-8” or restore a copy from the backups folder.")
        if not text.strip():
            return {}
        header = text.lstrip().splitlines()[0]
        delimiter = ";" if header.count(";") > header.count(",") else ","
        reader = csv.DictReader(io.StringIO(text.lstrip(), newline=""), delimiter=delimiter)
        if "date" not in [(f or "").strip().lower() for f in reader.fieldnames or []]:
            raise DataError(f"{LOG_FILE.name} has no “date” column, so it cannot be read. It was not "
                            f"changed. Restore a copy from the backups folder.")
        log = {}
        for raw in reader:
            row = {k.strip().lower(): v for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)}
            d = (row.get("date") or "").strip()
            if not d:
                continue
            rec = {}
            for f in NUMERIC:
                v = (row.get(f) or "").strip().replace(",", ".")
                if v:
                    try:
                        rec[f] = float(v)
                    except ValueError:
                        pass
            if (row.get("note") or "").strip():
                rec["note"] = row["note"].strip()
            if rec:
                log[d] = rec
        return log


def _fmt(v) -> str:
    if v is None:
        return ""
    return f"{v:.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def save_log(log: dict) -> None:
    with _lock:
        _backup_once_a_day()
        lines = [",".join(COLUMNS)]
        for d in sorted(log):
            rec = log[d]
            note = (rec.get("note") or "").replace('"', "'").replace("\n", " ")
            cells = [d] + [_fmt(rec.get(f)) for f in NUMERIC] + [f'"{note}"' if note else ""]
            lines.append(",".join(cells))
        _atomic_write(LOG_FILE, "\n".join(lines) + "\n")


def set_day(log: dict, day: str, values: dict) -> None:
    """Updates a day's fields with range checks. None/'' clears a field."""
    date.fromisoformat(day)
    rec = dict(log.get(day) or {})
    for f, v in values.items():
        if f == "note":
            v = str(v or "").strip()[:200]
            if v:
                rec["note"] = v
            else:
                rec.pop("note", None)
            continue
        if f not in NUMERIC:
            raise ValueError(f"unknown field: {f}")
        if v is None or v == "":
            rec.pop(f, None)
            continue
        x = float(str(v).replace(",", "."))
        lo, hi = LIMITS[f]
        if not lo <= x <= hi:
            raise ValueError(f"{LABELS[f]}: {x:g} is outside the range {lo}–{hi}")
        rec[f] = x
    if rec:
        log[day] = rec
    else:
        log.pop(day, None)


def load_settings() -> dict:
    with _lock:
        s = {"profile": dict(DEFAULT_PROFILE), "cycles": []}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
                s["profile"].update(raw.get("profile") or {})
                s["cycles"] = list(raw.get("cycles") or [])
                s["cycles"].sort(key=lambda c: c["start"])
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                raise DataError(f"{SETTINGS_FILE.name} is damaged and cannot be read "
                                f"({e.__class__.__name__}). It was not changed. Fix it or restore a backup.")
        return s


def save_settings(s: dict) -> None:
    with _lock:
        s["cycles"].sort(key=lambda c: c["start"])
        _atomic_write(SETTINGS_FILE, json.dumps(s, ensure_ascii=False, indent=2) + "\n")


def export_backup() -> dict:
    """Full backup: profile, cycles and the log in a single file."""
    s = load_settings()
    return {"app": "FatLossTracker", "format": 1, "exported": date.today().isoformat(),
            "profile": s["profile"], "cycles": s["cycles"], "log": load_log()}


def restore_backup(profile: dict, cycles: list, log: dict) -> None:
    """Replaces all data with the contents of a backup (the old files are kept in backups/)."""
    with _lock:
        BACKUPS.mkdir(parents=True, exist_ok=True)
        stamp = date.today().isoformat()
        for src in (LOG_FILE, SETTINGS_FILE):
            if src.exists():
                shutil.copy2(src, BACKUPS / f"before-restore-{stamp}-{src.name}")
        merged = dict(DEFAULT_PROFILE)
        merged.update({k: v for k, v in (profile or {}).items() if k in DEFAULT_PROFILE})
        save_settings({"profile": merged, "cycles": cycles})
        save_log(log)
