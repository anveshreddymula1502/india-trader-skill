# The morning routine

Runs every weekday at 08:45 IST (cron `15 3 * * 1-5`, UTC) as a Claude Code
cloud routine, or by hand: "follow schedules/morning.md". It scans the daily
charts before the open, checks the news on the hits, and sends one
notification: today's watchlist.

**Never place, approve, sync or flatten an order here.** Only `scan.py` and
`news.py` run.

## Memory

The same private data repo as the evening routine (`schedules/evening.md`).
This routine reads it and adds one file, `reports/YYYY-MM-DD-morning.md`. It
never pushes `watchlist.json` or `state/`: those belong to your PC, and a
cloud copy of them would make `git -C trader pull` fail there.

## Steps

1. **Get the data.** If `trader/` is missing, clone the data repo into it
   (or link the checkout you already have); otherwise
   `git -C trader pull --ff-only`. If neither works, notify that and stop.

2. **Work on a copy.** The tools read and write `trader/` in the folder they
   run from, so:
   ```bash
   W=$(mktemp -d) && cp -r trader "$W/trader" && cd "$W"
   ```
   and run every tool below by its full path in the skill repo.

3. **Is the market open today?**
   `python3 <skill>/trader-scanner/scan.py daily --json > daily.json`. If it
   says the market is closed (a weekend or an NSE holiday), stop with no
   notification.

4. **News on the hits.**
   `python3 <skill>/trader-news/news.py --symbols <every hit> --dry-run --json > news.json`.
   `--dry-run` leaves the seen-state alone, so the evening run still shows
   everything. Also read `trader/reports/latest.json` from last night: its
   `results_due` covers the whole market.

5. **Write `trader/reports/YYYY-MM-DD-morning.md`** (the IST date):
   1. **Skip today:** every hit with results due today or the next trading
      day, from `news.json` or `latest.json`. One line each, with the date.
   2. **Watchlist:** the other hits, grouped by setup (breakout_20d,
      bull_flag, reclaim_ma20, oversold, oversold_bounce), with the close and
      the level that matters. Mark a hit with an important filing or headline
      since yesterday, and say what it is in a few words.
   3. Every `note` either tool printed, as written.

   Facts only, from the tools' output. A hit is a chart that matched a rule,
   not a buy.

6. **Save.** Copy only the report back, then push it:
   ```bash
   cp "$W/trader/reports/YYYY-MM-DD-morning.md" <skill>/trader/reports/
   git -C <skill>/trader add reports && git -C <skill>/trader commit -m "Morning YYYY-MM-DD" && git -C <skill>/trader push
   ```

7. **Notify** with a push notification, under 300 characters:
   `Morning: N setups. Watch: SYM1 (breakout_20d), SYM2 (bull_flag), ... Skip (results): SYM3.`
   Name at most six. If there are no hits, say so in one line.
