import inspect
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from _load import load, FIX

deals = load("trader-deals", "deals")
news = load("trader-news", "news")
facts = load("trader-analyst", "facts")

D = os.path.join(FIX, "trader-deals")


def bulk():
    with open(os.path.join(D, "bulk.csv"), encoding="utf-8") as fh:
        return deals.parse_deals(fh.read(), "bulk")


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = deals.main(argv)
    return code, out.getvalue(), err.getvalue()


class Parse(unittest.TestCase):
    def test_bulk(self):
        b = bulk()
        self.assertEqual(len(b), 87)
        top = max(b, key=lambda d: d["value"])
        self.assertEqual((top["symbol"], top["side"], top["qty"], top["price"], top["client"]),
                         ("EDELALTS", "BUY", 806167, 1679.75, "HDFC MUTUAL FUND"))
        self.assertEqual(deals.crore(top["value"]), "135.42")
        self.assertEqual(deals.crore(sum(d["value"] for d in b)), "1,234.97")

    def test_an_empty_block_file(self):
        with open(os.path.join(D, "block.csv"), encoding="utf-8") as fh:
            self.assertEqual(deals.parse_deals(fh.read(), "block"), [])

    def test_a_wrong_file(self):
        with self.assertRaises(deals.DealsError):
            deals.parse_deals("a,b\n1,2\n", "bulk")


class History(unittest.TestCase):
    def test_new_only_once(self):
        with tempfile.TemporaryDirectory() as d:
            now = deals.parse_now("2026-11-02 22:30")
            path = os.path.join(d, "deals.json")
            kept, new = deals.merge_history(path, bulk(), now)
            self.assertEqual((len(kept), len(new)), (87, 87))
            kept, new = deals.merge_history(path, bulk(), now)
            self.assertEqual((len(kept), len(new)), (87, 0))

    def test_cli_today_new_client_symbol(self):
        with tempfile.TemporaryDirectory() as d:
            common = ["--offline", D, "--now", "2026-11-02 22:30", "--history", os.path.join(d, "h.json"),
                      "--watchlist", os.path.join(d, "x"), "--portfolio", os.path.join(d, "x"),
                      "--plan", os.path.join(d, "x")]
            code, text, err = run(["today"] + common)
            self.assertEqual(code, 0, err)
            self.assertIn("87 bulk (₹1,234.97 cr), 0 block", text)
            self.assertIn("EDELALTS     BUY       806,167 @   1,679.75 = ₹   135.42 cr  HDFC MUTUAL FUND", text)
            self.assertEqual(run(["new"] + common)[0], 1)
            code, text, _ = run(["client", "hdfc mutual"] + common)
            self.assertIn("HDFC MUTUAL FUND", text)
            code, text, _ = run(["symbol", "EDELALTS"] + common)
            self.assertIn("EDELALTS     bought ₹316.39 cr, sold ₹0.00 cr", text)


class Disclosures(unittest.TestCase):
    def test_insider_and_takeover(self):
        with open(os.path.join(D, "nse-announcements.xml"), "rb") as fh:
            anns = deals.parse_announcements(fh.read())
        disc = deals.disclosures(anns)
        self.assertEqual([x["kind"] for x in disc], ["insider", "insider", "insider"])
        self.assertTrue(disc[0]["link"].endswith("Disclosure_Under_SEBI_PIT_Regulations.pdf"))


class SharedCode(unittest.TestCase):
    """news, analyst and deals each carry a copy of the feed parser and the archive: they must match."""

    def test_copies_match(self):
        for fn in ("parse_announcements", "parse_nse_time", "name_key", "parse_equity_list", "load_names",
                   "symbol_for", "merge_archive", "parse_time", "_json_ann", "save_json"):
            src = [inspect.getsource(getattr(m, fn)).replace("NewsError", "E").replace("FactsError", "E")
                   .replace("DealsError", "E") for m in (news, facts, deals)]
            self.assertEqual(src[0], src[1], fn)
            self.assertEqual(src[0], src[2], fn)


if __name__ == "__main__":
    unittest.main()
