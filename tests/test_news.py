import datetime
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from _load import load, FIX

news = load("trader-news", "news")

D = os.path.join(FIX, "trader-news")


def feed():
    with open(os.path.join(D, "nse-announcements.xml"), "rb") as fh:
        return news.parse_announcements(fh.read())


def names():
    return news.load_names(news.Fetcher(offline=D), None, datetime.date(2026, 11, 2))


def resolved():
    n = names()
    by_key = {}
    for s, name in n.items():
        by_key.setdefault(news.name_key(name), s)
    anns = feed()
    for a in anns:
        a["symbol"] = news.symbol_for(a["company"], a["link"], n, by_key)
    return anns


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = news.main(argv)
    return code, out.getvalue(), err.getvalue()


class Names(unittest.TestCase):
    def test_name_keys(self):
        self.assertEqual(news.name_key("Procter &amp; Gamble Health Limited"), "procter and gamble health")
        self.assertEqual(news.name_key("The Byke Hospitality Ltd"), "byke hospitality")

    def test_feed_companies_resolve_to_symbols(self):
        syms = {a["company"]: a["symbol"] for a in resolved()}
        self.assertEqual(syms["Marico Limited"], "MARICO")
        self.assertEqual(syms["UPL Limited"], "UPL")
        self.assertEqual(syms["Bosch Limited"], "BOSCHLTD")
        # a debt issuer is not an equity symbol
        self.assertIsNone(syms["National Bank for Agriculture and Rural Development"])


class Feed(unittest.TestCase):
    def test_items_carry_subject_text_and_ist_time(self):
        a = [x for x in feed() if x["link"].endswith("marico_02112026153942_Outcome.pdf")][0]
        self.assertEqual(a["subject"], "Outcome of Board Meeting")
        self.assertEqual(news.to_ist(a["time"]).strftime("%Y-%m-%d %H:%M"), "2026-11-02 15:40")

    def test_tags(self):
        by_link = {a["link"].rsplit("/", 1)[-1]: a for a in feed()}
        bosch = [a for a in feed() if a["company"] == "Bosch Limited"][0]
        self.assertEqual(news.filing_tags(bosch), ["board meeting", "bonus or split"])
        saj = by_link["SAJHOTELS_02112026173801_Disclosure_Under_SEBI_PIT_Regulations.pdf"]
        self.assertIn("insider", news.filing_tags(saj))

    def test_results_meeting_dates(self):
        renol = [a for a in feed() if a["company"].startswith("Renol Polychem")][0]
        self.assertEqual(news.meeting_date(renol), datetime.date(2026, 11, 5))
        bosch = [a for a in feed() if a["company"] == "Bosch Limited"][0]
        self.assertIsNone(news.meeting_date(bosch))      # a split, not results


class ResultsDue(unittest.TestCase):
    def test_due_tomorrow_and_later(self):
        anns = resolved()
        renol = [a for a in anns if a["company"].startswith("Renol Polychem")][0]
        renol["symbol"] = "RENOL"
        due = news.results_due(anns, {"RENOL": None}, datetime.date(2026, 11, 4))
        self.assertEqual(due, {"RENOL": datetime.date(2026, 11, 5)})
        lines = news.render_due(due, datetime.date(2026, 11, 4))
        self.assertTrue(lines[0].startswith("RESULTS DUE THU 05 NOV  RENOL"), lines)
        self.assertTrue(news.render_due(due, datetime.date(2026, 11, 2))[0].startswith("results ahead"))
        self.assertTrue(news.render_due(due, datetime.date(2026, 11, 5))[0].startswith("RESULTS DUE TODAY"))

    def test_the_next_trading_day_skips_the_diwali_holiday(self):
        self.assertEqual(news.next_trading_day(datetime.date(2026, 11, 9)), datetime.date(2026, 11, 11))


class Headlines(unittest.TestCase):
    def test_google_news_titles_drop_the_publisher(self):
        with open(os.path.join(D, "gnews-MARICO.xml"), "rb") as fh:
            items = news.parse_gnews(fh.read(), "MARICO")
        self.assertEqual(len(items), 15)
        self.assertFalse(any(i["title"].endswith(" - " + i["source"]) for i in items))

    def test_moves(self):
        with open(os.path.join(D, "chart-RELIANCE.json"), "rb") as fh:
            m = news.parse_chart(fh.read(), "RELIANCE")
        self.assertEqual((m["price"], m["prev_close"], m["pct"]), (1300.0, 1164.9, 11.6))


class Cli(unittest.TestCase):
    def test_a_run_and_a_second_run(self):
        with tempfile.TemporaryDirectory() as d:
            argv = ["--symbols", "MARICO", "RELIANCE", "--offline", D, "--now", "2026-11-02 22:30",
                    "--state", os.path.join(d, "news.json"), "--archive", os.path.join(d, "ann.json"),
                    "--portfolio", os.path.join(d, "x"), "--watchlist", os.path.join(d, "x"),
                    "--plan", os.path.join(d, "x")]
            code, text, err = run(argv)
            self.assertEqual(code, 0, err)
            self.assertIn("RELIANCE   ₹1,300.00 +11.60%", text)
            self.assertIn("MOVING", text)
            self.assertIn("Outcome of Board Meeting", text)
            self.assertIn("2026-11-02 15:40 IST  MARICO", text)
            with open(os.path.join(d, "ann.json"), encoding="utf-8") as fh:
                self.assertEqual(len(json.load(fh)["items"]), 173)
            code, text, _ = run(argv)
            self.assertEqual(code, 1)
            self.assertIn("Nothing new.", text)

    def test_an_unknown_symbol_is_noted(self):
        with tempfile.TemporaryDirectory() as d:
            code, text, _ = run(["--symbols", "NOSUCHCO", "--offline", D, "--now", "2026-11-02 22:30",
                                 "--dry-run", "--no-headlines", "--state", os.path.join(d, "s.json")])
            self.assertIn("NOSUCHCO is not on NSE's equity list", text)

    def test_market_shows_every_filing_but_fetches_headlines_for_yours_only(self):
        fetched = []
        get = news.Fetcher.get

        def spy(self, url, name):
            fetched.append(name)
            return get(self, url, name)

        news.Fetcher.get = spy
        try:
            with tempfile.TemporaryDirectory() as d:
                code, text, err = run(["--market", "--symbols", "MARICO", "--offline", D,
                                       "--now", "2026-11-02 22:30", "--dry-run",
                                       "--state", os.path.join(d, "s.json")])
        finally:
            news.Fetcher.get = get
        self.assertEqual(code, 0, err)
        self.assertIn("NEPHROPLUS", text)
        self.assertIn("2026-11-02 15:40 IST  MARICO", text)
        self.assertEqual(sorted(n for n in fetched if n.startswith(("gnews-", "chart-"))),
                         ["chart-MARICO.json", "gnews-MARICO.xml"])

    def test_market_runs_with_no_symbols_of_your_own(self):
        with tempfile.TemporaryDirectory() as d:
            x = os.path.join(d, "x")
            code, text, err = run(["--market", "--offline", D, "--now", "2026-11-02 22:30", "--dry-run",
                                   "--state", os.path.join(d, "s.json"),
                                   "--portfolio", x, "--watchlist", x, "--plan", x])
            self.assertEqual(code, 0, err)
            self.assertIn("NEPHROPLUS", text)
            code, _, _ = run(["--offline", D, "--now", "2026-11-02 22:30", "--dry-run",
                              "--portfolio", x, "--watchlist", x, "--plan", x])
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
