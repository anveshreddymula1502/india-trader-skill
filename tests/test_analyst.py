import datetime
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from _load import load, FIX

facts = load("trader-analyst", "facts")

D = os.path.join(FIX, "trader-analyst")


def fund(sym):
    with open(os.path.join(D, "fundamentals-%s.json" % sym), "rb") as fh:
        return facts.parse_fundamentals(fh.read())


def anns():
    n = facts.load_names(facts.Fetcher(offline=D), None, datetime.date(2026, 11, 2))
    by_key = {}
    for s, name in n.items():
        by_key.setdefault(facts.name_key(name), s)
    with open(os.path.join(D, "nse-announcements.xml"), "rb") as fh:
        items = facts.parse_announcements(fh.read())
    for a in items:
        a["symbol"] = facts.symbol_for(a["company"], a["link"], n, by_key)
    return items


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = facts.main(argv)
    return code, out.getvalue(), err.getvalue()


class Numbers(unittest.TestCase):
    def test_fiscal_labels(self):
        self.assertEqual(facts.fiscal_label("2026-09-30"), "Q2 FY27")
        self.assertEqual(facts.fiscal_label("2026-03-31"), "Q4 FY26")
        self.assertEqual(facts.fiscal_label("2025-12-31"), "Q3 FY26")

    def test_crore(self):
        self.assertEqual(facts.cr(3.957e10), "3,957")
        self.assertEqual(facts.cr(3.09468e12), "3,09,468")
        self.assertEqual(facts.cr(None), "-")

    def test_marico(self):
        r = facts.analyse(fund("MARICO"))
        top = r["rows"][0]
        self.assertEqual((top["end"], top["fiscal"]), ("2026-06-30", "Q1 FY27"))
        self.assertEqual((top["revenue_yoy"], top["eps_diluted"], top["eps_yoy"]), (22.9, 4.85, 24.7))
        self.assertEqual(r["gaps"], [])

    def test_a_missing_quarter_is_a_gap_not_a_guess(self):
        r = facts.analyse(fund("RELIANCE"))
        self.assertEqual(r["gaps"], ["2025-09-30"])
        self.assertNotIn("2025-09-30", [x["end"] for x in r["rows"]])


class Filings(unittest.TestCase):
    def test_the_newest_results_day(self):
        best, others = facts.latest_results(anns(), "MARICO")
        self.assertTrue(best["link"].endswith("marico_02112026153942_Outcome.pdf"))
        self.assertEqual(best["subject"], "Outcome of Board Meeting")
        # the con-call recording is not the results; the earnings update is a same-day extra
        self.assertEqual([o["subject"] for o in others], ["General Updates"])

    def test_periods(self):
        items = {a["link"].rsplit("/", 1)[-1]: a for a in anns()}
        self.assertEqual(facts.period_of(items["marico_02112026154319_SEInt.pdf"]),
                         (datetime.date(2026, 9, 30), "stated"))
        self.assertEqual(facts.period_of(items["marico_02112026153942_Outcome.pdf"]),
                         (datetime.date(2026, 9, 30), "assumed"))

    def test_no_filing_for_reliance_in_this_feed(self):
        self.assertEqual(facts.latest_results(anns(), "RELIANCE"), (None, []))


class Cli(unittest.TestCase):
    def test_the_stale_note(self):
        with tempfile.TemporaryDirectory() as d:
            code, text, err = run(["MARICO", "--offline", D, "--now", "2026-11-02 22:30",
                                   "--metrics", os.path.join(d, "m.json")])
            self.assertEqual(code, 0, err)
            self.assertIn("Marico Limited (MARICO), NSE", text)
            self.assertIn("NOTE: Yahoo does not have the Q2 FY27 quarter (ending 2026-09-30) yet", text)
            with open(os.path.join(d, "m.json")) as fh:
                row = json.load(fh)["rows"][0]
            self.assertEqual((row["symbol"], row["latest_filing_period"]), ("MARICO", "2026-09-30"))


if __name__ == "__main__":
    unittest.main()
