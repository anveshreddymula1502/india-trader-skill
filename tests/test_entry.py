import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from _load import load, FIX

entry = load("trader-entry", "entry")

CHART = os.path.join(FIX, "trader-entry", "RELIANCE-60d5m.json.gz")


def chart():
    return entry.get_chart("RELIANCE", "5m", offline=CHART)


def at(when, **kw):
    return entry.evaluate(chart(), entry.parse_now(when), **kw)


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = entry.main(argv)
    return code, out.getvalue(), err.getvalue()


class Symbols(unittest.TestCase):
    def test_nse_symbols_map_to_yahoo(self):
        self.assertEqual(entry.yahoo_symbol("reliance"), "RELIANCE.NS")
        self.assertEqual(entry.yahoo_symbol("RELIANCE.NS"), "RELIANCE.NS")
        self.assertEqual(entry.yahoo_symbol("500325.BO"), "500325.BO")
        self.assertEqual(entry.nse_symbol("RELIANCE.NS"), "RELIANCE")
        self.assertIn("M%26M.NS", entry.chart_path("M&M", "1d", "5m"))
        self.assertIn("BAJAJ-AUTO.NS", entry.chart_path("bajaj-auto", "1d", "5m"))

    def test_the_chart_is_read_as_the_nse_symbol(self):
        self.assertEqual(chart()["symbol"], "RELIANCE")
        with self.assertRaises(entry.EntryError):
            entry.get_chart("TCS", "5m", offline=CHART)


class Orb(unittest.TestCase):
    def test_the_worked_example_triggers_at_9_35(self):
        r = at("2026-11-02 09:36")
        self.assertEqual(r["status"], "triggered")
        self.assertEqual(r["opening_range"]["high"], 1231.6)
        self.assertEqual(r["opening_range"]["low"], 1214.6)
        self.assertEqual(r["opening_range"]["bars"], 3)
        t = r["trigger"]
        self.assertEqual((t["time"], t["bar_start"], t["bar_index"], t["price"]), ("9:35 AM", "09:30", 3, 1234.5))
        self.assertEqual(t["pct_over"], 0.24)
        self.assertEqual((r["opens"], r["closes"]), ("09:15", "15:30"))

    def test_the_range_is_still_forming_at_9_22(self):
        r = at("2026-11-02 09:22")
        self.assertEqual((r["status"], r["phase"]), ("waiting", "forming"))
        self.assertEqual(r["opening_range"]["bars"], 1)

    def test_before_the_open(self):
        r = at("2026-11-02 09:05")
        self.assertEqual(r["phase"], "pre-open")
        self.assertIn("9:15", r["reason"])

    def test_a_holiday_is_closed(self):
        r = at("2026-10-20 10:00")
        self.assertEqual(r["status"], "no-data")
        self.assertIn("Dussehra", r["reason"])
        self.assertEqual(r["next_open"], "2026-10-21 09:15")

    def test_the_default_cutoff_is_14_30(self):
        self.assertEqual(at("2026-11-02 09:36")["no_entries_after"], "14:30")
        # a level the price never closed above expires at the cutoff
        r = at("2026-11-02 14:31", setup="level", level=99999)
        self.assertEqual(r["status"], "expired")
        self.assertIn("14:30", r["reason"])

    def test_no_entries_before_9_30_by_default(self):
        self.assertEqual(entry.DEFAULTS["no_entries_before"], "09:30")


class Cli(unittest.TestCase):
    def test_check_writes_entry_json(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "entry.json")
            code, text, _ = run(["check", "reliance", "--offline", CHART, "--now", "2026-11-02 09:36",
                                 "--write", out])
            self.assertEqual(code, 0)
            self.assertIn("TRIGGERED 9:35 AM at ₹1234.50", text)
            with open(out, encoding="utf-8") as fh:
                doc = json.load(fh)
            self.assertEqual((doc["symbol"], doc["status"], doc["price"], doc["bar_index"]),
                             ("RELIANCE", "triggered", 1234.5, 3))

    def test_watch_replays_the_morning(self):
        with tempfile.TemporaryDirectory() as d:
            code, text, _ = run(["watch", "RELIANCE", "--offline", CHART, "--now", "2026-11-02 09:10",
                                 "--out", os.path.join(d, "e.json"), "--config", os.path.join(d, "none.json")])
            self.assertEqual(code, 0)
            self.assertIn("opening range set: high ₹1231.60, low ₹1214.60", text)
            self.assertIn("TRIGGERED", text)


if __name__ == "__main__":
    unittest.main()
