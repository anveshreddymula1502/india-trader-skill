import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from _load import load, FIX

scan = load("trader-scanner", "scan")

D = os.path.join(FIX, "trader-scanner")
WALL = os.path.join(D, "nifty50-5m-2026-11-02.json.gz")
SPARK = os.path.join(D, "spark-3mo")


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = scan.main(argv)
    return code, out.getvalue(), err.getvalue()


class Universe(unittest.TestCase):
    def test_nifty_50(self):
        with open(os.path.join(D, "ind_nifty50list.csv"), encoding="utf-8") as fh:
            kept, counts = scan.parse_index_list(fh.read())
        self.assertEqual(len(kept), 50)
        self.assertIn("RELIANCE", dict(kept))
        self.assertIn("M&M", dict(kept))

    def test_the_full_equity_list_keeps_the_eq_series(self):
        with open(os.path.join(D, "EQUITY_L.csv"), encoding="utf-8") as fh:
            kept, counts = scan.parse_equity_list(fh.read())
        self.assertEqual((counts["rows"], len(kept), counts["series BE"], counts["series BZ"]), (2635, 2365, 228, 42))
        self.assertEqual(dict(kept)["RELIANCE"], "Reliance Industries Limited")

    def test_the_cli_writes_the_universe(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "u.txt")
            code, text, _ = run(["universe", "--index", "nifty50", "--offline", D, "--out", out])
            self.assertEqual(code, 0)
            with open(out, encoding="utf-8") as fh:
                self.assertEqual(len(fh.read().splitlines()), 50)

    def test_a_wrong_file_is_refused(self):
        with self.assertRaises(scan.ScanError):
            scan.parse_equity_list("a,b\n1,2\n")


class Yahoo(unittest.TestCase):
    def test_symbols(self):
        self.assertEqual(scan.to_yahoo("RELIANCE"), "RELIANCE.NS")
        self.assertEqual(scan.from_yahoo("M&M.NS"), "M&M")
        self.assertIn("M%26M.NS,BAJAJ-AUTO.NS", scan.spark_path(["M&M", "BAJAJ-AUTO"], "1d", "5m"))


class Orb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data, failed = scan.load_offline(WALL)
        day, cutoff = scan.orb_window(scan.parse_now("2026-11-02 09:45"), None, 15,
                                      scan.parse_hhmm("14:30"))
        cls.hits, cls.counts, _ = scan.scan_orb(data, sorted(data), day, cutoff, 15, min_price=50)

    def test_14_of_50_broke_out_by_9_45(self):
        self.assertEqual((self.counts["scanned"], self.counts["hits"]), (50, 14))
        self.assertEqual([h["symbol"] for h in self.hits[:5]],
                         ["COALINDIA", "HINDUNILVR", "LT", "MAXHEALTH", "RELIANCE"])

    def test_reliance_is_the_worked_example(self):
        r = [h for h in self.hits if h["symbol"] == "RELIANCE"][0]
        self.assertEqual((r["at"], r["price"], r["or_high"], r["or_low"], r["bar_index"]),
                         ("9:35 AM", 1234.5, 1231.6, 1214.6, 3))

    def test_too_early(self):
        with self.assertRaises(scan.ScanError) as e:
            scan.orb_window(scan.parse_now("2026-11-02 09:32"), None, 15, None)
        self.assertIn("9:15", str(e.exception))

    def test_a_holiday(self):
        with self.assertRaises(scan.ScanError):
            scan.orb_window(scan.parse_now("2026-10-20 10:00"), None, 15, None)


class Daily(unittest.TestCase):
    def test_the_pre_market_scan(self):
        data, _ = scan.load_offline(SPARK)
        hits, counts, last = scan.scan_daily(data, sorted(data), scan.parse_now("2026-11-02 08:30"), 50, 500000)
        self.assertEqual(last.isoformat(), "2026-10-30")
        self.assertEqual((counts["fetched"], counts["scanned"], counts["hits"]), (50, 46, 19))
        self.assertEqual(hits[0]["symbol"], "INFY")

    def test_the_cli_in_rupees(self):
        code, text, _ = run(["daily", "--offline", SPARK, "--now", "2026-11-02 08:30", "--no-write", "--quiet"])
        self.assertEqual(code, 0)
        self.assertIn("₹50+ and 500,000+ shares", text)
        self.assertIn("₹1,185.00", text)


if __name__ == "__main__":
    unittest.main()
