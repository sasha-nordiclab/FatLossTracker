#!/usr/bin/env python3
"""Fat Loss Tracker — a local weight and calorie tracker built around 4-week cycles.

This is the server side: it does the maths and serves the interface page. It is used
both by the standalone app (desktop.py) and when running from source in a browser:

    python3 app.py            (opens http://127.0.0.1:8765 in the browser)
    python3 app.py --no-open  (server only)

Only the Python 3.9+ standard library is needed. Data lives in
~/Library/Application Support/Fat Loss Tracker and is never sent anywhere.
"""
from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import webbrowser
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from flt import __version__, core, store

# In the bundled app (PyInstaller) resources live in sys._MEIPASS
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
INDEX = ROOT / "static" / "index.html"
CYCLE_KEYS = ("start", "weeks", "rate_pct", "maintenance", "coef", "protein_per_lbm",
              "start_weight", "start_bf", "start_mode", "note")


CYCLE_LABELS = {"rate_pct": "Rate", "maintenance": "Maintenance calories", "coef": "Energy cost of 1 kg per week",
                "protein_per_lbm": "Protein per kg LBM", "start_weight": "Starting weight", "start_bf": "Starting body fat %",
                "birth_year": "Birth year", "height": "Height", "activity": "Activity",
                "goal_weight": "Goal weight", "carb_share": "Carb share"}


class ApiError(Exception):
    pass


def find_cycle(settings: dict, cid: str) -> dict:
    for c in settings["cycles"]:
        if c["id"] == cid:
            return c
    raise ApiError("Cycle not found")


def clean_cycle(raw: dict) -> dict:
    try:
        start = date.fromisoformat(str(raw.get("start")))
    except ValueError:
        raise ApiError("Invalid cycle start date")
    weeks = raw.get("weeks") or ["cut"] * 4
    if len(weeks) != 4 or any(w not in core.WEEK_MODES for w in weeks):
        raise ApiError("Four weeks are required: cut or maint")

    def num(key, lo, hi, default=None, required=False):
        v = raw.get(key)
        if v in (None, ""):
            if required:
                raise ApiError(f"Required field is empty: {CYCLE_LABELS.get(key, key)}")
            return default
        try:
            x = float(str(v).replace(",", "."))
        except ValueError:
            raise ApiError(f"Not a number: {CYCLE_LABELS.get(key, key)}")
        if not lo <= x <= hi:
            raise ApiError(f"{CYCLE_LABELS.get(key, key)}: {x:g} is outside the range {lo:g}–{hi:g}")
        return x

    return {
        "id": start.isoformat(), "start": start.isoformat(), "weeks": list(weeks),
        "rate_pct": num("rate_pct", 0, 2, 0.7), "maintenance": num("maintenance", 800, 8000, required=True),
        "coef": num("coef", 300, 1300, 840), "protein_per_lbm": num("protein_per_lbm", 1, 4.5, 2.4),
        "start_weight": num("start_weight", 30, 250), "start_bf": num("start_bf", 3, 60),
        "start_mode": "manual" if raw.get("start_mode") == "manual" else "auto",
        "note": str(raw.get("note") or "")[:300],
    }


PROFILE_RANGES = (("birth_year", 1920, None), ("height", 120, 230), ("activity", 1.0, 2.5),
                  ("goal_weight", 30, 250), ("carb_share", 0.1, 0.9))


def apply_profile(p: dict, raw, today: date) -> dict:
    """Copies the valid profile fields from raw into p; a value out of range is an error."""
    if not isinstance(raw, dict):
        raise ApiError("Profile must be an object")
    if raw.get("sex") in ("m", "f"):
        p["sex"] = raw["sex"]
    for key, lo, hi in PROFILE_RANGES:
        if key not in raw:
            continue
        v = raw[key]
        if v in (None, ""):
            p[key] = None
            continue
        hi = today.year - 10 if hi is None else hi
        try:
            x = float(str(v).replace(",", "."))
        except ValueError:
            raise ApiError(f"Not a number: {CYCLE_LABELS.get(key, key)}")
        if not lo <= x <= hi:
            raise ApiError(f"{CYCLE_LABELS.get(key, key)}: {x:g} is outside the range {lo:g}–{hi:g}")
        p[key] = int(x) if key == "birth_year" else x
    return p


def cycle_brief(c: dict, today: date) -> dict:
    s = date.fromisoformat(c["start"])
    e = s + timedelta(days=core.CYCLE_DAYS - 1)
    return {"id": c["id"], "start": c["start"], "end": e.isoformat(), "active": s <= today <= e,
            "weeks": c.get("weeks"), "imported": bool(c.get("imported"))}


def history(settings: dict, log: dict, today: date) -> dict:
    rows = []
    for c in settings["cycles"]:
        a = core.analyze_cycle(c, log, settings["profile"], today)
        s, p = a["summary"], a["params"]
        rows.append({"id": c["id"], "start": a["start"], "end": a["end"], "weeks": c.get("weeks"),
                     "start_weight": s["start_weight"], "last_avg": s["last_avg"], "change": s["change"],
                     "total_goal": s["total_goal"], "avg_kcal": s["avg_kcal"], "maintenance": p["maintenance"],
                     "target": p["target_cut"], "tdee": a["tdee"]["best"], "kg_week": (a["trend"] or {}).get("kg_week"),
                     "earned": s["earned"], "n_weights": s["n_weights"], "n_kcal": s["n_kcal"], "active": s["active"]})
    weekly = []
    if log:
        first = date.fromisoformat(min(log))
        ws = first - timedelta(days=first.weekday())
        last = date.fromisoformat(max(log))
        while ws <= last:
            st = core.window_stats(log, ws)
            if st["n_weight"] >= 3:
                weekly.append({"week": ws.isoformat(), "weight": round(st["avg_weight"], 2),
                               "kcal": round(st["avg_kcal"]) if st["n_kcal"] >= 3 else None})
            ws += timedelta(days=7)
    return {"cycles": rows, "weekly": weekly}


class Handler(BaseHTTPRequestHandler):
    server_version = "FatLossTracker/1.0"

    def log_message(self, fmt, *args):  # quiet server: only errors go to the console
        if args and str(args[1])[:1] in "45":
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    # --- helpers ---
    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _local_only(self) -> bool:
        """Requests are accepted only from this machine and only from the app's own page."""
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            return False
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost"):
            return False
        return True

    def _today(self) -> date:
        return self.server.today or date.today()

    # --- routes ---
    def do_GET(self):
        if not self._local_only():
            return self._json({"error": "forbidden"}, 403)
        url = urlparse(self.path)
        q = parse_qs(url.query)
        try:
            if url.path in ("/", "/index.html"):
                return self._send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
            if url.path == "/backup.json":
                body = json.dumps(store.export_backup(), ensure_ascii=False, indent=1).encode("utf-8")
                return self._send(200, body, "application/json; charset=utf-8",
                                  {"Content-Disposition": f'attachment; filename="fat-loss-tracker-backup-{self._today().isoformat()}.json"'})
            if url.path == "/export.csv":
                body = store.LOG_FILE.read_bytes() if store.LOG_FILE.exists() else b"date\n"
                return self._send(200, body, "text/csv; charset=utf-8",
                                  {"Content-Disposition": 'attachment; filename="fat-loss-log.csv"'})
            settings, log, today = store.load_settings(), store.load_log(), self._today()
            if url.path == "/api/state":
                p = settings["profile"]
                return self._json({"today": today.isoformat(), "profile": p, "version": __version__,
                                   "needs_profile": not (p.get("birth_year") and p.get("height")),
                                   "has_data": bool(log),
                                   "cycles": [cycle_brief(c, today) for c in settings["cycles"]],
                                   "activity_factors": core.ACTIVITY_FACTORS, "data_dir": str(store.DATA)})
            if url.path == "/api/cycle":
                c = find_cycle(settings, q.get("id", [""])[0])
                return self._json(core.analyze_cycle(c, log, settings["profile"], today))
            if url.path == "/api/history":
                return self._json(history(settings, log, today))
            if url.path == "/api/suggest":
                return self._json(core.suggest_cycle(log, settings["cycles"], settings["profile"], today))
            return self._json({"error": "not found"}, 404)
        except ApiError as e:
            return self._json({"error": str(e)}, 400)
        except (ValueError, KeyError, TypeError, AttributeError) as e:  # e.g. a damaged data file
            return self._json({"error": str(e) or e.__class__.__name__}, 500)

    def do_POST(self):
        if not self._local_only():
            return self._json({"error": "forbidden"}, 403)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 <= n <= 8_000_000:
                raise ApiError("Request is too large")
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict):
                raise ApiError("The request body must be a JSON object")
            settings, log, today = store.load_settings(), store.load_log(), self._today()
            path = urlparse(self.path).path

            if path == "/api/day":
                c = find_cycle(settings, body["cycle"])  # before anything is written
                store.set_day(log, body["date"], body.get("values") or {})
                store.save_log(log)
                return self._json(core.analyze_cycle(c, log, settings["profile"], today))

            if path == "/api/cycle":
                new = clean_cycle(body.get("cycle") or {})
                old_id = body.get("id")
                s_new = date.fromisoformat(new["start"])
                for c in settings["cycles"]:
                    if c["id"] == old_id:
                        continue
                    if abs((date.fromisoformat(c["start"]) - s_new).days) < core.CYCLE_DAYS:
                        raise ApiError(f"Overlaps the cycle that starts on {c['start']}: a cycle lasts 28 days")
                settings["cycles"] = [c for c in settings["cycles"] if c["id"] != old_id]
                settings["cycles"].append(new)
                store.save_settings(settings)
                return self._json({"id": new["id"]})

            if path == "/api/cycle/delete":
                find_cycle(settings, body.get("id"))
                settings["cycles"] = [c for c in settings["cycles"] if c["id"] != body["id"]]
                store.save_settings(settings)
                return self._json({"ok": True})

            if path == "/api/profile":
                p = apply_profile(settings["profile"], body.get("profile") or {}, today)
                store.save_settings(settings)
                return self._json({"profile": p})

            if path == "/api/calc":
                return self._json(core.calculator(body))

            if path == "/api/reveal":  # show the data folder in Finder
                store.DATA.mkdir(parents=True, exist_ok=True)
                subprocess.Popen(["open", str(store.DATA)])
                return self._json({"ok": True})

            if path == "/api/restore":
                if body.get("app") != "FatLossTracker" or not isinstance(body.get("log"), dict):
                    raise ApiError("This is not a Fat Loss Tracker backup file")
                new_log = {}
                for day, rec in body["log"].items():
                    store.set_day(new_log, day, rec)
                cycles = []
                for raw in body.get("cycles") or []:
                    c = clean_cycle(raw)
                    if raw.get("imported"):
                        c["imported"] = True
                    cycles.append(c)
                profile = apply_profile(dict(store.DEFAULT_PROFILE), body.get("profile") or {}, today)
                store.restore_backup(profile, cycles, new_log)
                return self._json({"ok": True, "days": len(new_log), "cycles": len(cycles)})

            return self._json({"error": "not found"}, 404)
        except (ApiError, ValueError, KeyError, TypeError, AttributeError) as e:
            return self._json({"error": str(e) or e.__class__.__name__}, 400)


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def make_server(port: int = 0, today: date | None = None) -> ThreadingHTTPServer:
    """Creates the server on 127.0.0.1 (port=0 means any free port)."""
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    srv.today = today
    return srv


def main():
    ap = argparse.ArgumentParser(description="Fat Loss Tracker")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD), for testing")
    args = ap.parse_args()
    url = f"http://127.0.0.1:{args.port}/"
    if port_in_use(args.port):
        print(f"The tracker is already running: {url}")
        if not args.no_open:
            webbrowser.open(url)
        return
    srv = make_server(args.port, date.fromisoformat(args.today) if args.today else None)
    print(f"Fat Loss Tracker: {url}\nData: {store.DATA}\nStop: Ctrl+C")
    if not args.no_open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
