import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from _load import load, ROOT, FIX

ticket = load("trader-broker", "ticket")
paper = load("trader-broker", "paper")
check = load("trader-risk", "check")

CFG = os.path.join(ROOT, "trader-budget", "config.example.json")
CHART = os.path.join(FIX, "trader-broker", "RELIANCE-60d5m.json.gz")
NOW = "2026-11-02 09:36"
ORDER = {"symbol": "RELIANCE", "exchange": "NSE", "product": "MIS", "side": "buy", "qty": "60", "type": "market",
         "time_in_force": "day", "order_class": "bracket", "take_profit_limit_price": "1245.90",
         "stop_loss_stop_price": "1223.10",
         "plan": {"entry": 1234.5, "stop": 1223.1, "target": 1245.9, "max_loss": 757.11, "flat_by": "15:10"}}


def call(mod, argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = mod.main(argv)
    return code, out.getvalue(), err.getvalue()


class Ticket(unittest.TestCase):
    def test_plain_words(self):
        self.assertEqual(ticket.plain(ORDER),
                         "BUY 60 RELIANCE (NSE MIS), market, good for today / stop-loss 1223.10 / target 1245.90 / "
                         "max loss about ₹757.11 if the stop fills at 1223.10, charges included (it can fill worse "
                         "in a fast market)")

    def test_kite_calls_are_three_orders(self):
        calls = ticket.kite_calls(ORDER)
        self.assertEqual([c["step"] for c in calls], ["entry", "stop-loss", "target"])
        self.assertEqual(calls[0]["args"], {"variety": "regular", "exchange": "NSE", "tradingsymbol": "RELIANCE",
                                            "transaction_type": "BUY", "quantity": 60, "product": "MIS",
                                            "order_type": "MARKET", "validity": "DAY"})
        self.assertEqual((calls[1]["args"]["order_type"], calls[1]["args"]["trigger_price"],
                          calls[1]["args"]["transaction_type"]), ("SL-M", 1223.1, "SELL"))
        self.assertEqual((calls[2]["args"]["order_type"], calls[2]["args"]["price"]), ("LIMIT", 1245.9))

    def test_a_limit_entry_carries_its_price(self):
        calls = ticket.kite_calls(dict(ORDER, type="limit", limit_price="1234.00"))
        self.assertEqual((calls[0]["args"]["order_type"], calls[0]["args"]["price"]), ("LIMIT", 1234.0))

    def test_yes_rules(self):
        self.assertTrue(ticket.parse_yes("yes", ORDER)[0])
        self.assertTrue(ticket.parse_yes("yes 60 RELIANCE", ORDER)[0])
        self.assertFalse(ticket.parse_yes("ok", ORDER)[0])
        self.assertFalse(ticket.parse_yes("yes to all", ORDER)[0])
        self.assertFalse(ticket.parse_yes("yes but wait", ORDER)[0])
        self.assertFalse(ticket.parse_yes("yes 80", ORDER)[0])
        self.assertFalse(ticket.parse_yes("yes TCS", ORDER, ["RELIANCE", "TCS"])[0])

    def test_the_log_is_in_ist(self):
        self.assertEqual(ticket.ist_iso(ticket.parse_now(NOW)), "2026-11-02T09:36:00+05:30")

    def test_unknown_broker(self):
        with self.assertRaises(ticket.TicketError):
            ticket.broker_of({"broker": "alpaca"})


class PaperRoundTrip(unittest.TestCase):
    """approve -> paper.py place -> paper.py sync, on the worked example's real bars."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = lambda *x: os.path.join(self.d, *x)
        shutil.copy(CFG, self.p("config.json"))
        with open(self.p("orders.json"), "w") as fh:
            json.dump({"orders": [ORDER]}, fh)
        res = check.check([ORDER], json.load(open(CFG)), now=check.parse_now(NOW))
        with open(self.p("risk.json"), "w") as fh:
            json.dump(res, fh)
        self.common = ["--config", self.p("config.json"), "--state", self.p("broker.json")]

    def tearDown(self):
        shutil.rmtree(self.d)

    def ticket(self, *argv):
        return call(ticket, list(argv) + self.common + ["--orders", self.p("orders.json"), "--risk",
                                                        self.p("risk.json"), "--now", NOW])

    def paper(self, cmd, *argv, now=NOW):
        extra = ["--orders", self.p("orders.json"), "--risk", self.p("risk.json")] if cmd == "place" else []
        return call(paper, [cmd] + list(argv) + self.common + extra +
                    ["--portfolio", self.p("portfolio.json"), "--book", self.p("paper.json"), "--now", now])

    def test_nothing_fills_without_a_yes(self):
        code, _, err = self.paper("place", "--index", "1", "--interval", "5m", "--offline", CHART)
        self.assertEqual(code, 1)
        self.assertIn("no yes recorded", err)

    def test_the_target_fills_at_10_25(self):
        code, text, err = self.ticket("show")
        self.assertEqual(code, 0, err)
        self.assertIn("READY", text)
        self.assertEqual(self.ticket("approve", "--index", "1", "--reply", "yes")[0], 0)
        code, text, err = self.paper("place", "--index", "1", "--interval", "5m", "--offline", CHART)
        self.assertEqual(code, 0, err)
        self.assertIn("bought 60 RELIANCE at 1235.20 (last 1234.50 + 0.05% slippage, on the tick) (09:35 IST), "
                      "charges ₹28.51", text)
        code, text, err = self.paper("sync", "--interval", "5m", "--offline", CHART, now="2026-11-02 15:20")
        self.assertEqual(code, 0, err)
        self.assertIn("sold 60 at 1245.90 (target) at 10:25 IST", text)
        with open(self.p("portfolio.json")) as fh:
            pf = json.load(fh)
        self.assertEqual(pf, {"cash": 100568.49, "positions": []})
        with open(self.p("paper.json")) as fh:
            pos = json.load(fh)["positions"][0]
        self.assertEqual((pos["status"], pos["exit_reason"], pos["net"]), ("closed", "target", 568.49))
        # trader-risk now sees the placed entry: a second RELIANCE buy today is a duplicate
        with open(self.p("broker.json")) as fh:
            state = json.load(fh)
        again = check.check([ORDER], json.load(open(CFG)), now=check.parse_now("2026-11-02 11:00"), state=state)
        self.assertEqual(again["results"][0]["verdict"], "BLOCK")

    def test_flat_by_squares_off(self):
        far = dict(ORDER, take_profit_limit_price="1400.00", stop_loss_stop_price="1100.00",
                   plan=dict(ORDER["plan"], stop=1100.0, target=1400.0, max_loss=900.0))
        with open(self.p("orders.json"), "w") as fh:
            json.dump({"orders": [far]}, fh)
        res = check.check([far], dict(json.load(open(CFG)), min_reward_risk=0, max_loss_per_trade_inr=10000,
                                      max_daily_loss_inr=20000),
                          now=check.parse_now(NOW))
        with open(self.p("risk.json"), "w") as fh:
            json.dump(res, fh)
        self.assertEqual(self.ticket("approve", "--index", "1", "--reply", "yes")[0], 0)
        self.paper("place", "--index", "1", "--interval", "5m", "--offline", CHART)
        code, text, _ = self.paper("sync", "--interval", "5m", "--offline", CHART, now="2026-11-02 12:00")
        self.assertIn("still open", text)
        code, text, _ = self.paper("sync", "--interval", "5m", "--offline", CHART, now="2026-11-02 15:20")
        self.assertIn("(flat-by) at 15:10 IST", text)
        with open(self.p("paper.json")) as fh:
            pos = json.load(fh)["positions"][0]
        # the square-off is a market sell: it slips under the 15:10 bar's open, onto the tick
        self.assertEqual(round(pos["exit"] * 10) / 10, pos["exit"])

    def test_an_explicit_price_does_not_slip(self):
        self.assertEqual(self.ticket("approve", "--index", "1", "--reply", "yes")[0], 0)
        code, text, err = self.paper("place", "--index", "1", "--price", "1234.50")
        self.assertEqual(code, 0, err)
        self.assertIn("bought 60 RELIANCE at 1234.50 (", text)


class Slippage(unittest.TestCase):
    def test_market_fills_land_worse_on_the_tick(self):
        self.assertEqual(paper.slipped("buy", 1234.5, 0.05), 1235.2)     # 1235.12 up to the 0.10 tick
        self.assertEqual(paper.slipped("sell", 1223.1, 0.05), 1222.4)    # 1222.49 down to the tick
        self.assertEqual(paper.slipped("buy", 7.43, 0.05), 7.44)         # the 0.01 tick under 250
        self.assertEqual(paper.slipped("buy", 1234.5, 0), 1234.5)

    def test_the_setting(self):
        class A(object):
            slippage = None
        self.assertEqual(paper.slippage_pct(A(), {}), 0.05)
        self.assertEqual(paper.slippage_pct(A(), {"paper_slippage_pct": 0}), 0.0)
        A.slippage = 0.1
        self.assertEqual(paper.slippage_pct(A(), {"paper_slippage_pct": 0}), 0.1)
        A.slippage = 7
        with self.assertRaises(paper.PaperError):
            paper.slippage_pct(A(), {})


class Charges(unittest.TestCase):
    def test_legs_add_up_to_the_round_trip(self):
        size = load("trader-budget", "size")
        cfg = json.load(open(CFG))
        legs = (paper.leg_charges("buy", 60, 1234.5, paper.charge_rates(cfg)) +
                paper.leg_charges("sell", 60, 1223.1, paper.charge_rates(cfg)))
        self.assertAlmostEqual(legs, size.charges(60, 1234.5, 1223.1, size.charge_rates(cfg)), delta=0.02)


if __name__ == "__main__":
    unittest.main()
