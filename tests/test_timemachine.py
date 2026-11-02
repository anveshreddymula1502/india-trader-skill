import gzip
import unittest

from _load import load, FIX

tm = load("trader-timemachine", "timemachine")

CHART = FIX + "/trader-timemachine/RELIANCE-60d5m.json.gz"
PLAN = {"symbol": "RELIANCE", "side": "buy", "date": "2026-11-02", "setup": "orb", "entry": 1234.5,
        "entry_time": "9:35 AM", "entry_bar": 3, "stop": 1223.1, "target": 1245.9, "tick": 0.1,
        "opening_range": {"high": 1231.6, "low": 1214.6, "minutes": 15}, "stop_rule": "or_mid",
        "interval": "5m", "flat_by": "15:10"}


def text():
    with gzip.open(CHART, "rt", encoding="utf-8") as fh:
        return fh.read()


def run(plan=None, **kw):
    p = tm.normalize_plan(dict(PLAN, **(plan or {})))
    return tm.time_machine(text(), p, tm.parse_now("2026-11-02 09:36"), **kw)


class Session(unittest.TestCase):
    def test_75_bars_from_9_15(self):
        self.assertEqual((tm.SESSION_BARS, tm.OPEN_MIN, tm.CLOSE_MIN), (75, 555, 930))

    def test_entry_time_is_the_bar_close(self):
        p = tm.normalize_plan(PLAN)
        self.assertEqual((p["entry_bar"], p["entry_time"]), (3, "9:35 AM"))

    def test_nse_symbols_pass(self):
        for s in ("M&M", "BAJAJ-AUTO", "RELIANCE.NS", "500325.BO"):
            tm.normalize_plan(dict(PLAN, symbol=s))

    def test_ticks(self):
        self.assertEqual(tm.tick_for(1234.5), 0.1)
        self.assertEqual(tm.tick_away(1223.15, True, 0.1), 1223.1)
        self.assertEqual(tm.tick_near(1245.95, 0.1), 1246.0)


class WorkedExample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = run()

    def test_replays_end_at_the_flat_by(self):
        m = self.doc["mc"]
        self.assertEqual(m["until"], "15:10")
        self.assertEqual(m["bars_left"], 67)

    def test_the_pool_skips_the_short_session(self):
        # Yahoo leaves the 15:20 and 15:25 bars empty on most days: a 15:10 replay still finds 58 sessions
        m = self.doc["mc"]
        self.assertEqual((m["pool_sessions"], m["pool_from"], m["pool_to"]), (58, "2026-08-06", "2026-10-30"))
        self.assertEqual([x["date"] for x in self.doc["data"]["short_sessions_left_out"]], ["2026-10-15"])

    def test_the_numbers_repeat_with_seed_19(self):
        m = self.doc["mc"]
        self.assertEqual((m["p_target"], m["p_stop"], m["p_neither"]), (0.264, 0.3292, 0.4068))
        self.assertEqual(self.doc["verdict"], "Leans toward the stop: target first 26.4 % vs stop first 32.9 %.")

    def test_the_history_replay(self):
        h = self.doc["history"]
        self.assertEqual(h["rule"]["stop_rule"], "or_mid")
        self.assertEqual((h["sessions"], h["triggered"], h["target"], h["stop"], h["close"]), (58, 28, 13, 11, 4))

    def test_to_the_close_finds_too_few_sessions(self):
        with self.assertRaises(tm.TMError) as e:
            run(until="15:30")
        self.assertIn("15:20 and 15:25", str(e.exception))


if __name__ == "__main__":
    unittest.main()
