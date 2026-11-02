"""The market clock is copied into every tool: IST, the NSE session and the 2026 holidays must agree."""

import datetime
import unittest

from _load import load

TOOLS = [load("trader-entry", "entry"), load("trader-exit", "exit"), load("trader-scanner", "scan"),
         load("trader-risk", "check"), load("trader-alerts", "alerts"), load("trader-timemachine", "timemachine"),
         load("trader-budget", "size"), load("trader-broker", "ticket")]


class Clock(unittest.TestCase):
    def test_ist_is_utc_plus_five_thirty_all_year(self):
        for m in TOOLS:
            for utc in (datetime.datetime(2026, 1, 15, 3, 45), datetime.datetime(2026, 7, 15, 3, 45)):
                self.assertEqual(m.to_ist(utc), utc + datetime.timedelta(hours=5, minutes=30), m.__name__)
                self.assertEqual(m.ist_to_utc(m.to_ist(utc)), utc, m.__name__)

    def test_a_naive_now_is_ist(self):
        for m in TOOLS:
            self.assertEqual(m.parse_now("2026-11-02 09:15"), datetime.datetime(2026, 11, 2, 3, 45), m.__name__)
            self.assertEqual(m.parse_now("2026-11-02T03:45:00Z"), datetime.datetime(2026, 11, 2, 3, 45))

    def test_every_copy_of_the_holiday_list_is_the_same(self):
        lists = [m.NSE_HOLIDAYS for m in TOOLS if hasattr(m, "NSE_HOLIDAYS")]
        self.assertEqual(len(lists), 5)
        for h in lists:
            self.assertEqual(h, lists[0])
        self.assertEqual(len(lists[0]), 15)
        # the three weekday holidays inside the fixtures' 60 days have no bars on Yahoo
        for d in ("2026-09-14", "2026-10-02", "2026-10-20"):
            self.assertIn(d, lists[0])
        for d in lists[0]:
            self.assertLess(datetime.date.fromisoformat(d).weekday(), 5, d)

    def test_the_session_is_9_15_to_15_30(self):
        for m in TOOLS:
            if hasattr(m, "OPEN"):
                self.assertEqual((m.OPEN, m.CLOSE), (datetime.time(9, 15), datetime.time(15, 30)), m.__name__)

    def test_no_us_clock_is_left(self):
        for m in TOOLS:
            for gone in ("eastern_offset", "to_eastern", "NYSE_EARLY_CLOSE", "NYSE_HOLIDAYS"):
                self.assertFalse(hasattr(m, gone), "%s.%s" % (m.__name__, gone))


if __name__ == "__main__":
    unittest.main()
