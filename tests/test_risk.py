import json
import os
import unittest

from _load import load, ROOT

check = load("trader-risk", "check")

CFG = os.path.join(ROOT, "trader-budget", "config.example.json")
NOW = "2026-11-02 09:36"
ORDER = {"symbol": "RELIANCE", "exchange": "NSE", "product": "MIS", "side": "buy", "qty": "60", "type": "market",
         "time_in_force": "day", "order_class": "bracket", "take_profit_limit_price": "1245.90",
         "stop_loss_stop_price": "1223.10",
         "plan": {"entry": 1234.5, "stop": 1223.1, "target": 1245.9, "max_loss": 757.11}}


def cfg(**over):
    with open(CFG) as fh:
        c = json.load(fh)
    c.update(over)
    return c


def one(order=None, now=NOW, state=None, **over):
    res = check.check([dict(ORDER, **(order or {}))], cfg(**over), now=check.parse_now(now), state=state)
    return res["results"][0], res


class Pass(unittest.TestCase):
    def test_the_worked_example_passes_with_charges_in_the_max_loss(self):
        r, res = one()
        self.assertEqual(r["verdict"], "PASS", r["reasons"])
        self.assertEqual(r["max_loss"], 757.11)
        self.assertEqual(r["reward_risk"], 1.0)
        self.assertEqual(res["now_ist"], "2026-11-02 09:36")

    def test_fingerprint_matches_the_broker(self):
        ticket = load("trader-broker", "ticket")
        self.assertEqual(check.fingerprint(ORDER), ticket.fingerprint(ORDER))
        self.assertEqual(check.ORDER_FIELDS, ticket.ORDER_FIELDS)


class Block(unittest.TestCase):
    def assertBlocked(self, word, **kw):
        r, _ = one(**kw)
        self.assertEqual(r["verdict"], "BLOCK")
        self.assertTrue(any(x.startswith(word) for x in r["reasons"]), r["reasons"])

    def test_off_tick_prices(self):
        self.assertBlocked("format: stop_loss_stop_price 1223.15 is not on the ₹0.10 tick",
                           order={"stop_loss_stop_price": "1223.15"})
        # a 0.05 tick is fine with "tick_size": 0.05
        r, _ = one(order={"stop_loss_stop_price": "1223.15"}, tick_size=0.05)
        self.assertFalse(any("tick" in x for x in r["reasons"]), r["reasons"])

    def test_rupee_amounts_and_fractions(self):
        self.assertBlocked("format: Indian exchanges take a whole-share qty", order={"qty": None, "notional": "75000"})
        self.assertBlocked("format: whole shares only", order={"qty": "60.5"})

    def test_exchange_and_product(self):
        self.assertBlocked("format: exchange is NSE or BSE", order={"exchange": "NYSE"})
        self.assertBlocked("format: product is MIS", order={"product": "NRML"})

    def test_cnc_is_allowed_with_a_warning(self):
        r, _ = one(order={"product": "CNC"})
        self.assertEqual(r["verdict"], "PASS", r["reasons"])
        self.assertTrue(any("delivery" in w for w in r["warnings"]))

    def test_f_and_o_is_off(self):
        self.assertBlocked("asset: NIFTY26NOV24000CE looks like a futures or options contract",
                           order={"symbol": "NIFTY26NOV24000CE"})
        self.assertBlocked("asset: RELIANCE26NOVFUT", order={"symbol": "RELIANCE26NOVFUT"})

    def test_nse_symbols_are_equities(self):
        for s in ("M&M", "BAJAJ-AUTO", "500325.BO"):
            r, _ = one(order={"symbol": s})
            self.assertFalse(any(x.startswith("asset") for x in r["reasons"]), (s, r["reasons"]))

    def test_max_loss_counts_the_charges(self):
        # 60 x 11.40 = 684 fits ₹700, but not with ₹73.11 of charges on top
        self.assertBlocked("loss: 60 shares x 11.40 risk a share + ₹73.11 charges = ₹757.11",
                           max_loss_per_trade_inr=700)
        r, _ = one(max_loss_per_trade_inr=700, charges=False)
        self.assertEqual(r["verdict"], "PASS", r["reasons"])

    def test_the_entry_window(self):
        self.assertBlocked("window: no new entries before 09:30", now="2026-11-02 09:20")
        self.assertBlocked("window: no new entries after 14:30", now="2026-11-02 14:31")
        self.assertBlocked("window: the market is closed today (NSE holiday: Diwali Balipratipada",
                           now="2026-11-10 10:00")
        self.assertBlocked("window: the market is closed (", now="2026-11-02 15:31")

    def test_margin_is_off(self):
        self.assertBlocked("cash: needs", budget=50000)

    def test_a_second_buy_the_same_day(self):
        state = {"orders": [{"status": "placed", "date": "2026-11-02", "symbol": "RELIANCE", "side": "buy",
                             "kind": "entry", "max_loss": 757.11}]}
        self.assertBlocked("duplicate: a buy RELIANCE was already placed today", state=state)

    def test_no_pdt_rule(self):
        self.assertNotIn("pdt_guard", check.DEFAULTS)


class Exit(unittest.TestCase):
    def test_selling_what_you_hold_is_never_blocked_by_the_window(self):
        pf = {"cash": 25930, "positions": [{"ticker": "RELIANCE", "shares": 60, "lots": [{"shares": 60, "cost": 74070}]}]}
        sell = {"symbol": "RELIANCE", "exchange": "NSE", "product": "MIS", "side": "sell", "qty": "60",
                "type": "market", "time_in_force": "day"}
        res = check.check([sell], cfg(), portfolio=pf, prices={"RELIANCE": 1240.0},
                          now=check.parse_now("2026-11-02 15:10"))
        r = res["results"][0]
        self.assertEqual((r["kind"], r["verdict"]), ("exit", "PASS"), r["reasons"])


if __name__ == "__main__":
    unittest.main()
