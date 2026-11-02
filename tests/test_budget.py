import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from _load import load, ROOT

size = load("trader-budget", "size")

CFG = os.path.join(ROOT, "trader-budget", "config.example.json")
PLAN = {"symbol": "RELIANCE", "side": "buy", "date": "2026-11-02", "setup": "orb", "entry": 1234.5,
        "entry_time": "9:35 AM", "stop": 1223.1, "target": 1245.9, "flat_by": "15:10"}
TODAY = "2026-11-02"


def cfg(**over):
    with open(CFG) as fh:
        c = json.load(fh)
    c.update(over)
    return c


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = size.main(argv)
    return code, out.getvalue(), err.getvalue()


class Charges(unittest.TestCase):
    def test_a_round_trip_on_the_default_schedule(self):
        rates = size.charge_rates(cfg())
        # 63 RELIANCE in at 1174.30, out at 1163.30: worked by hand in the docstring's terms
        self.assertEqual(size.charges(63, 1174.3, 1163.3, rates), 73.08)
        self.assertEqual(size.charges(60, 1234.5, 1223.1, rates), 73.11)

    def test_small_orders_pay_the_percentage_not_the_cap(self):
        rates = size.charge_rates(cfg())
        # ₹10,000 each way: brokerage 3 + 3 instead of 20 + 20
        self.assertLess(size.charges(10, 1000, 1000, rates), 12)

    def test_charges_can_be_turned_off_or_overridden(self):
        self.assertIsNone(size.charge_rates(cfg(charges=False)))
        self.assertEqual(size.charges(60, 1234.5, 1223.1, None), 0.0)
        self.assertEqual(size.charge_rates(cfg(charges={"brokerage_max": 0}))["brokerage_max"], 0.0)


class Sizing(unittest.TestCase):
    def test_the_worked_example(self):
        s = size.size_trade(PLAN, cfg(), today=TODAY)
        self.assertEqual((s["qty"], s["bound_by"]), (60, "position cap"))
        self.assertEqual((s["cost"], s["charges_at_stop"], s["max_loss"]), (74070.0, 73.11, 757.11))
        self.assertEqual(s["net_at_target"], 610.5)
        order = size.bracket_order(s)
        self.assertEqual({k: order[k] for k in ("symbol", "exchange", "product", "side", "qty", "type",
                                                "stop_loss_stop_price", "take_profit_limit_price")},
                         {"symbol": "RELIANCE", "exchange": "NSE", "product": "MIS", "side": "buy", "qty": "60",
                          "type": "market", "stop_loss_stop_price": "1223.10", "take_profit_limit_price": "1245.90"})

    def test_max_loss_binds_with_the_charges_inside_it(self):
        s = size.size_trade(PLAN, cfg(budget=1000000, max_order_inr=1000000), today=TODAY)
        self.assertEqual(s["bound_by"], "max loss")
        self.assertLessEqual(s["max_loss"], 1000)
        # one more share would break the ₹1,000 limit once its charges are in
        rates = size.charge_rates(cfg())
        q = s["qty"] + 1
        self.assertGreater(q * 11.4 + size.charges(q, 1234.5, 1223.1, rates), 1000)
        # without charges the same limit fits more shares
        self.assertGreater(size.size_trade(PLAN, cfg(budget=1000000, max_order_inr=1000000, charges=False),
                                           today=TODAY)["qty"], s["qty"])

    def test_a_move_too_small_for_the_fees_is_refused(self):
        p = dict(PLAN, entry=100.0, stop=99.95, target=100.05)   # 750 shares: ₹37.50 of move, about ₹60 of fees
        s = size.size_trade(p, cfg(min_reward_risk=0), today=TODAY)
        self.assertIsNotNone(s["refusal"])
        self.assertIn("too small for the fees", s["refusal"])

    def test_a_plan_for_another_day_is_refused(self):
        with self.assertRaises(size.SizeError):
            size.size_trade(PLAN, cfg(), today="2026-11-03")

    def test_money_uses_indian_grouping(self):
        self.assertEqual(size.money(100000), "₹1,00,000")
        self.assertEqual(size.money(757.11), "₹757.11")
        self.assertEqual(size.money(-413.38), "-₹413.38")


class Cli(unittest.TestCase):
    def test_write_orders(self):
        with tempfile.TemporaryDirectory() as d:
            pp, op = os.path.join(d, "plan.json"), os.path.join(d, "orders.json")
            with open(pp, "w") as fh:
                json.dump(PLAN, fh)
            code, text, err = run(["--plan", pp, "--config", CFG, "--portfolio", os.path.join(d, "none.json"),
                                   "--now", "2026-11-02 09:36", "--write", op])
            self.assertEqual(code, 0, err)
            self.assertIn("plus ₹73.11 charges = ₹757.11", text)
            with open(op, encoding="utf-8") as fh:
                doc = json.load(fh)
            self.assertIs(doc["paper"], True)
            self.assertEqual(doc["orders"][0]["plan"]["max_loss"], 757.11)


if __name__ == "__main__":
    unittest.main()
