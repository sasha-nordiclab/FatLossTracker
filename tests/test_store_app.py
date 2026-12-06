"""Storage and HTTP API tests. Every test runs on its own temporary data folder."""
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app  # noqa: E402
from flt import store  # noqa: E402


class TempData(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name, value in (("DATA", self.dir), ("LOG_FILE", self.dir / "log.csv"),
                            ("SETTINGS_FILE", self.dir / "settings.json"), ("BACKUPS", self.dir / "backups")):
            patcher = mock.patch.object(store, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)


class LogFile(TempData):
    def test_round_trip(self):
        log = {}
        store.set_day(log, "2026-02-01", {"weight": "80,5", "kcal": 2100, "note": "a, b"})
        store.save_log(log)
        self.assertEqual(store.load_log(), {"2026-02-01": {"weight": 80.5, "kcal": 2100.0, "note": "a, b"}})

    def test_reads_a_file_resaved_with_bom(self):
        store.LOG_FILE.write_text("\ufeffdate,weight,note\n2026-02-01,80,\n2026-02-02,79.8,\n", encoding="utf-8")
        self.assertEqual(store.load_log(), {"2026-02-01": {"weight": 80.0}, "2026-02-02": {"weight": 79.8}})

    def test_reads_semicolons_with_decimal_commas(self):
        store.LOG_FILE.write_text("date;weight;kcal;note\n2026-02-01;80,5;2100;ok\n", encoding="utf-8")
        self.assertEqual(store.load_log(), {"2026-02-01": {"weight": 80.5, "kcal": 2100.0, "note": "ok"}})

    def test_refuses_a_file_without_a_date_column(self):
        text = "day,weight\n2026-02-01,80\n"
        store.LOG_FILE.write_text(text, encoding="utf-8")
        with self.assertRaises(store.DataError):
            store.load_log()
        self.assertEqual(store.LOG_FILE.read_text(encoding="utf-8"), text)

    def test_damaged_settings_are_reported_not_replaced(self):
        store.SETTINGS_FILE.write_text("{bad", encoding="utf-8")
        with self.assertRaises(store.DataError):
            store.load_settings()
        self.assertEqual(store.SETTINGS_FILE.read_text(encoding="utf-8"), "{bad")


class Api(TempData):
    def setUp(self):
        super().setUp()
        quiet = mock.patch.object(app.Handler, "log_message", lambda *a: None)
        quiet.start()
        self.addCleanup(quiet.stop)
        self.srv = app.make_server(0, date(2026, 9, 15))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def call(self, path, body=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.url + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def make_cycle(self):
        code, r = self.call("/api/cycle", {"cycle": {"start": "2026-09-07", "maintenance": 2600}})
        self.assertEqual(code, 200)
        return r["id"]

    def test_day_is_saved_and_analysed(self):
        cid = self.make_cycle()
        code, r = self.call("/api/day", {"cycle": cid, "date": "2026-09-08", "values": {"weight": 80}})
        self.assertEqual(code, 200)
        self.assertEqual(store.load_log()["2026-09-08"]["weight"], 80.0)

    def test_day_for_an_unknown_cycle_writes_nothing(self):
        code, r = self.call("/api/day", {"cycle": "nope", "date": "2026-09-08", "values": {"weight": 80}})
        self.assertEqual((code, r["error"]), (400, "Cycle not found"))
        self.assertEqual(store.load_log(), {})

    def test_malformed_bodies_get_an_answer(self):
        for path, raw in (("/api/cycle", b"[]"), ("/api/restore", b"null"), ("/api/calc", b"5"),
                          ("/api/profile", b'{"profile": "x"}'), ("/api/day", b'{"cycle": 1, "date": "2026-09-08", "values": [1]}'),
                          ("/api/restore", b'{"app": "FatLossTracker", "log": {"2026-09-08": 5}}')):
            code, r = self.call(path, raw=raw)
            self.assertEqual(code, 400, (path, raw))
            self.assertTrue(r["error"])

    def test_damaged_settings_give_a_readable_error(self):
        store.SETTINGS_FILE.write_text("{bad", encoding="utf-8")
        code, r = self.call("/api/state")
        self.assertEqual(code, 500)
        self.assertIn("settings.json is damaged", r["error"])

    def test_restore_validates_the_profile(self):
        backup = {"app": "FatLossTracker", "format": 1, "cycles": [], "log": {"2026-09-08": {"weight": 80}},
                  "profile": {"sex": "f", "birth_year": 1990, "height": '170" onfocus="alert(1)'}}
        code, r = self.call("/api/restore", backup)
        self.assertEqual((code, r["error"]), (400, "Not a number: Height"))
        self.assertFalse(store.SETTINGS_FILE.exists())
        self.assertFalse(store.LOG_FILE.exists())
        backup["profile"]["height"] = "170,5"
        code, r = self.call("/api/restore", backup)
        self.assertEqual(code, 200)
        profile = store.load_settings()["profile"]
        self.assertEqual((profile["sex"], profile["birth_year"], profile["height"]), ("f", 1990, 170.5))


if __name__ == "__main__":
    unittest.main()
