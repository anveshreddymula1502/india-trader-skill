import os
import unittest

from _load import load, FIX

alerts = load("trader-alerts", "alerts")

QUOTES = os.path.join(FIX, "trader-alerts")
PLAN = {"symbol": "RELIANCE", "date": "2026-11-02", "stop": 1223.1, "target": 1245.9, "flat_by": "15:10",
        "stop_label": "opening-range midpoint", "target_label": "1R"}


def status(when):
    return alerts.market_status(alerts.parse_now(when))


class Clock(unittest.TestCase):
    def test_open_and_closed(self):
        self.assertTrue(status("2026-11-02 09:15")["open"])
        st = status("2026-11-02 09:05")
        self.assertEqual((st["open"], st["reason"], st["next_open"]), (False, "before the open", "2026-11-02 09:15"))
        self.assertFalse(status("2026-11-02 15:30")["open"])

    def test_holidays_and_weekends(self):
        st = status("2026-11-10 11:00")
        self.assertEqual(st["reason"], "NSE holiday: Diwali Balipratipada")
        self.assertEqual(st["next_open"], "2026-11-11 09:15")
        self.assertEqual(status("2026-11-07 11:00")["next_open"], "2026-11-09 09:15")
        self.assertFalse(status("2027-01-04 10:00")["calendar_known"])


class Quotes(unittest.TestCase):
    def test_offline_yahoo_quote(self):
        q, errors = alerts.get_quotes(["RELIANCE"], offline=QUOTES)
        self.assertEqual(errors, [])
        self.assertEqual(q["RELIANCE"]["currency"], "INR")
        self.assertGreater(q["RELIANCE"]["price"], 0)

    def test_yahoo_urls(self):
        self.assertIn("/RELIANCE.NS?", alerts.yahoo_url("RELIANCE"))
        self.assertIn("/M%26M.NS?", alerts.yahoo_url("M&M"))


class Rules(unittest.TestCase):
    def test_from_the_plan(self):
        rules = alerts.rules_from_plan(PLAN)
        self.assertEqual([(r["id"], r["type"]) for r in rules],
                         [("reliance-plan-stop", "stop"), ("reliance-plan-target", "target"),
                          ("reliance-flat-by", "time")])
        self.assertEqual(rules[2]["at"], "15:10")
        self.assertTrue(all(r["date"] == "2026-11-02" for r in rules))

    def test_the_flat_by_rings_once_at_15_10(self):
        rules = alerts.rules_from_plan(PLAN)
        quotes = {"RELIANCE": {"price": 1240.0}}
        rings, state = alerts.evaluate(rules, quotes, status("2026-11-02 15:09"), {}, alerts.parse_now("2026-11-02 15:09"))
        self.assertEqual(rings, [])
        rings, state = alerts.evaluate(rules, quotes, status("2026-11-02 15:10"), state, alerts.parse_now("2026-11-02 15:10"))
        self.assertEqual([r["id"] for r in rings], ["reliance-flat-by"])
        self.assertIn("MIS square-off", rings[0]["message"])
        rings, _ = alerts.evaluate(rules, quotes, status("2026-11-02 15:12"), state, alerts.parse_now("2026-11-02 15:12"))
        self.assertEqual(rings, [])

    def test_the_stop_rings_in_rupees(self):
        rules = alerts.rules_from_plan(PLAN)
        rings, _ = alerts.evaluate(rules, {"RELIANCE": {"price": 1222.0}}, status("2026-11-02 11:00"), {},
                                   alerts.parse_now("2026-11-02 11:00"))
        self.assertEqual(len(rings), 1)
        self.assertIn("₹1222.00: at or below your stop ₹1223.10", rings[0]["message"])


if __name__ == "__main__":
    unittest.main()
