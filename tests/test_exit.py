import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from decimal import Decimal

from _load import load

exit_ = load("trader-exit", "exit")


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = exit_.main(argv)
    return code, out.getvalue(), err.getvalue()


def compute(entry, stop, target="2R", **kw):
    sr, sp = exit_.parse_stop(stop)
    tr, tp = exit_.parse_target(target)
    return exit_.compute(entry, sr, sp, tr, tp, **kw)


class Ticks(unittest.TestCase):
    def test_the_nse_bands(self):
        for price, tick in ((7.43, "0.01"), (249.99, "0.01"), (250, "0.05"), (999.95, "0.05"), (1000, "0.10"),
                            (4999, "0.10"), (5000, "0.50"), (10000, "1.00"), (20000, "5.00"), (141230, "5.00")):
            self.assertEqual(exit_.tick_for(price), Decimal(tick), price)
        self.assertEqual(exit_.tick_for(1234.5, "0.05"), Decimal("0.05"))

    def test_stops_round_down_and_targets_round_half_up_to_the_tick(self):
        self.assertEqual(exit_.floor_tick("1163.35", Decimal("0.10")), Decimal("1163.30"))
        self.assertEqual(exit_.round_tick("1196.35", Decimal("0.10")), Decimal("1196.40"))
        self.assertEqual(exit_.floor_tick("140241.39", Decimal("5")), Decimal("140240.00"))


class Plan(unittest.TestCase):
    def test_the_worked_example(self):
        c = compute(1234.5, "or-mid", "1R", or_high=1231.6, or_low=1214.6)
        self.assertEqual((c["stop"], c["target"], c["risk"]), (Decimal("1223.10"), Decimal("1245.90"),
                                                               Decimal("11.40")))
        self.assertEqual(c["tick"], Decimal("0.10"))

    def test_an_off_tick_midpoint_rounds_away_from_the_entry(self):
        c = compute(1174.3, "or-mid", "2R", or_high=1170.5, or_low=1156.2)
        self.assertEqual((c["stop"], c["target"]), (Decimal("1163.30"), Decimal("1196.30")))
        self.assertIn("rounded down to the ₹0.1 tick", c["stop_detail"])

    def test_a_penny_stock_keeps_the_paisa_tick(self):
        c = compute(7.43, "pct:1.3", "1.5R")
        self.assertEqual((c["stop"], c["target"]), (Decimal("7.33"), Decimal("7.58")))

    def test_refusals(self):
        with self.assertRaises(exit_.PlanError):
            compute(1234.5, "price:1240")                       # stop above the entry
        with self.assertRaises(exit_.PlanError):
            compute(1234.5, "price:1234.1")                     # under 0.05% of the price
        with self.assertRaises(exit_.PlanError):
            compute(1234.5, "price:1200", "price:1230")         # target under the entry

    def test_money_uses_indian_grouping(self):
        self.assertEqual(exit_.money(141230), "₹1,41,230.00")
        self.assertEqual(exit_.money(1234.5), "₹1,234.50")
        self.assertEqual(exit_.money(12345678.9), "₹1,23,45,678.90")


class FlatBy(unittest.TestCase):
    def test_default_15_10(self):
        self.assertEqual(exit_.resolve_flat_by(None, None, dict(exit_.DEFAULTS), None), ("15:10", ""))

    def test_after_15_15_warns_about_the_brokers_square_off(self):
        t, note = exit_.resolve_flat_by(None, "15:20", dict(exit_.DEFAULTS), None)
        self.assertEqual(t, "15:20")
        self.assertIn("square off", note)

    def test_at_the_close_is_refused(self):
        with self.assertRaises(exit_.PlanError):
            exit_.resolve_flat_by(None, "15:30", dict(exit_.DEFAULTS), None)


class Cli(unittest.TestCase):
    def test_plan_from_entry_json(self):
        with tempfile.TemporaryDirectory() as d:
            ep, pp = os.path.join(d, "entry.json"), os.path.join(d, "plan.json")
            with open(ep, "w") as fh:
                json.dump({"symbol": "RELIANCE", "side": "buy", "setup": "orb", "date": "2026-11-02",
                           "status": "triggered", "time": "9:35 AM", "bar_index": 3, "price": 1234.5,
                           "interval": "5m", "opening_range": {"high": 1231.6, "low": 1214.6, "minutes": 15}}, fh)
            code, text, err = run(["plan", "--from", ep, "--target", "1R", "--now", "2026-11-02 09:36",
                                   "--config", os.path.join(d, "none.json"), "--write", pp])
            self.assertEqual(code, 0, err)
            self.assertIn("Stop          ₹1,223.10", text)
            with open(pp) as fh:
                plan = json.load(fh)
            self.assertEqual((plan["stop"], plan["target"], plan["tick"], plan["flat_by"], plan["entry_bar"]),
                             (1223.1, 1245.9, 0.1, "15:10", 3))


if __name__ == "__main__":
    unittest.main()
