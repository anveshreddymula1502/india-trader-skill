import json
import os
import re
import unittest

from _load import ROOT

# the India pack: the core trade pipeline, ported from the US day-trader skill
SKILLS = ["trader-scanner", "trader-news", "trader-entry", "trader-exit", "trader-timemachine", "trader-risk",
          "trader-budget", "trader-broker", "trader-alerts", "trader-analyst", "trader-deals"]
ABOUT = ("11 Claude skills for intraday trading on the NSE: scan the Nifty for setups, track the filings and the "
         "news, time every entry and exit, and replay every outcome before you risk a rupee. Paper trading first.")
# every skill carries the safety block
ORDER_PATH = SKILLS
US_ONLY = ["Alpaca", "place_stock_order", "NYSE", "Nasdaq", "pdt_guard", "_usd", "New York", "TSLA"]


def frontmatter(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return (m.group(1) if m else ""), text


def every_text_file():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "fixtures")]
        for f in files:
            if f.endswith((".md", ".py", ".json", ".csv", ".txt")) or f == "LICENSE":
                yield os.path.join(base, f)


class Repo(unittest.TestCase):
    def test_the_skill_folders_at_the_root(self):
        found = sorted(d for d in os.listdir(ROOT)
                       if os.path.isfile(os.path.join(ROOT, d, "SKILL.md")))
        self.assertEqual(found, sorted(SKILLS))

    def test_root(self):
        # trader/ is your own data (git-ignored), made by following GUIDE.md
        root = sorted(d for d in os.listdir(ROOT) if not d.startswith(".git") and d != "trader")
        self.assertEqual(root, sorted([".claude-plugin", "GUIDE.md", "LICENSE", "README.md", "schedules", "tests"]
                                      + SKILLS))

    def test_frontmatter_name_and_description(self):
        for s in SKILLS:
            fm, text = frontmatter(os.path.join(ROOT, s, "SKILL.md"))
            self.assertIn("name: %s\n" % s, fm + "\n", s)
            self.assertRegex(fm, r"description: ", s)
            self.assertGreater(len(fm), 200, "%s description is too thin" % s)
            self.assertGreater(len(text.splitlines()), 60, s)

    def test_every_skill_says_how_to_run_python_on_windows(self):
        for s in SKILLS:
            _, text = frontmatter(os.path.join(ROOT, s, "SKILL.md"))
            self.assertIn("On Windows, run the commands with `python` instead of `python3`", text, s)

    def test_order_path_skills_carry_the_safety_rule(self):
        for s in ORDER_PATH:
            _, text = frontmatter(os.path.join(ROOT, s, "SKILL.md"))
            low = " ".join(text.lower().split())
            self.assertIn("not financial advice", low, s)
            self.assertIn("yes", low, s)
            self.assertIn("sebi", low, s)

    def test_plugin_manifest_points_at_the_root_skills(self):
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json")) as fh:
            plugin = json.load(fh)
        self.assertEqual(plugin["name"], "india-trader-skill")
        self.assertEqual(plugin["skills"], "./")
        self.assertEqual(plugin["description"], ABOUT)
        with open(os.path.join(ROOT, ".claude-plugin", "marketplace.json")) as fh:
            market = json.load(fh)
        self.assertEqual(market["name"], "india-trader-skill")
        self.assertEqual(market["plugins"][0]["name"], "india-trader-skill")

    def test_readme(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            readme = " ".join(fh.read().split())
        self.assertTrue(readme.startswith("# The India Trader skill"))
        for line in (ABOUT, "## Fine print", "Not financial advice", "Paper first"):
            self.assertIn(line, readme)
        for s in SKILLS:
            self.assertIn("/" + s, readme, s)

    def test_no_em_dashes(self):
        for path in every_text_file():
            with open(path, encoding="utf-8", errors="replace") as fh:
                self.assertNotIn(chr(0x2014), fh.read(), os.path.relpath(path, ROOT))

    def test_nothing_american_is_left_in_the_tools(self):
        for s in SKILLS:
            folder = os.path.join(ROOT, s)
            for f in os.listdir(folder):
                if not os.path.isfile(os.path.join(folder, f)):
                    continue
                with open(os.path.join(folder, f), encoding="utf-8") as fh:
                    text = fh.read()
                for word in US_ONLY:
                    self.assertNotIn(word, text, "%s/%s: %s" % (s, f, word))
                self.assertNotRegex(text, r"\$\d", "%s/%s: a dollar amount" % (s, f))

    def test_every_tool_runs_on_python_3_8(self):
        # no 3.9+ only modules or syntax in the tools (the README promises 3.8)
        for s in SKILLS:
            folder = os.path.join(ROOT, s)
            for f in os.listdir(folder):
                if not f.endswith(".py"):
                    continue
                with open(os.path.join(folder, f), encoding="utf-8") as fh:
                    src = fh.read()
                for bad in ("import zoneinfo", "from zoneinfo", ".removeprefix(", ".removesuffix(",
                            "match ", "list[", "dict[", "tuple["):
                    if bad == "match ":
                        self.assertNotRegex(src, r"(?m)^\s+match \w+.*:$", "%s/%s" % (s, f))
                    elif bad.endswith("["):
                        self.assertNotRegex(src, r"(?<![\w.])%s" % re.escape(bad), "%s/%s" % (s, f))
                    else:
                        self.assertNotIn(bad, src, "%s/%s" % (s, f))

    def test_intraday_limits_ship_in_the_example_config(self):
        with open(os.path.join(ROOT, "trader-budget", "config.example.json")) as fh:
            cfg = json.load(fh)
        for k in ("max_loss_per_trade_inr", "max_daily_loss_inr", "max_trades_per_day", "min_reward_risk",
                  "require_stop", "no_entries_after", "flat_by", "charges", "exchange", "product"):
            self.assertIn(k, cfg, k)
        self.assertIs(cfg["require_stop"], True)
        self.assertEqual((cfg["exchange"], cfg["product"], cfg["flat_by"]), ("NSE", "MIS", "15:10"))
        self.assertIs(cfg.get("allow_short", False), False)
        self.assertIs(cfg.get("allow_margin", False), False)

    def test_paper_trading_is_the_default(self):
        with open(os.path.join(ROOT, "trader-budget", "config.example.json")) as fh:
            cfg = json.load(fh)
        self.assertIs(cfg["paper"], True)
        self.assertEqual(cfg["broker"], "paper")
        self.assertIs(cfg.get("allow_options", False), False)


if __name__ == "__main__":
    unittest.main()
