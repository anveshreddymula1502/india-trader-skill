# The breakout routine

Runs every weekday at 09:40 IST (cron `10 4 * * 1-5`, UTC) as a Claude Code
cloud routine, or by hand: "follow schedules/breakout.md". It scans for
opening-range breakouts, takes each one through the whole pipeline (news,
entry, exit plan, odds, size, risk check), and notifies you of the ones that
PASS your rules.

**Never place, approve, sync or flatten an order here.** Nobody is there to
say yes. A PASS is a candidate for you to look at, not an order: you build
the real plan on your PC and say yes there.

## Memory

The same private data repo as the evening routine (`schedules/evening.md`).
This routine reads it and adds one file, `reports/YYYY-MM-DD-breakout.md`. It
never pushes `watchlist.json`, `plan.json`, `orders.json` or `state/`.

`check.py` counts today's trades and losses from `trader/state/`. The cloud
copy only knows what you have pushed, so a candidate here can still BLOCK on
your PC if you have already traded today. Your PC's check is the one that
counts.

## Steps

1. **Get the data.** If `trader/` is missing, clone the data repo into it
   (or link the checkout you already have); otherwise
   `git -C trader pull --ff-only`. If neither works, notify that and stop.

2. **Work on a copy.** The tools read and write `trader/` in the folder they
   run from, and there is only one `plan.json`, so:
   ```bash
   W=$(mktemp -d) && cp -r trader "$W/trader" && cd "$W"
   ```
   and run every tool below by its full path in the skill repo.

3. **Scan.** `python3 <skill>/trader-scanner/scan.py orb --json > orb.json`.
   If it says the market is closed, stop with no notification. If there are
   no hits, notify `09:40: no opening-range breakouts.` and stop.

4. **News.** `python3 <skill>/trader-news/news.py --symbols <every hit> --dry-run --json > news.json`,
   plus `trader/reports/latest.json` from last night. Drop every hit with
   results due today or the next trading day; list them under Skipped.

5. **Each remaining hit**, the five furthest over their range first, one at a
   time (each step reads what the one before it wrote):
   ```bash
   python3 <skill>/trader-entry/entry.py check SYM --write
   python3 <skill>/trader-exit/exit.py plan --write
   python3 <skill>/trader-timemachine/timemachine.py run --write --json
   python3 <skill>/trader-budget/size.py --write --json
   python3 <skill>/trader-risk/check.py --no-write --json
   ```
   Stop on the first step that fails, and record why: not triggered,
   expired, no data, BLOCK (with the reason as `check.py` gives it). Keep for
   each: the trigger time and price, the stop, the target, the shares and
   the ₹ at risk, the time machine's `p_target` and `p_stop`, and the
   verdict.

6. **Write `trader/reports/YYYY-MM-DD-breakout.md`** (the IST date):
   1. **PASS:** one block each: symbol, trigger time and price, stop,
      target, shares, ₹ at risk, odds of target first and stop first, and
      how many minutes old the trigger is now. A trigger more than one bar
      old is a late entry: say so.
   2. **BLOCK or not taken:** one line each, with the reason.
   3. **Skipped for results**, and every `note` the tools printed.

   Facts only, from the tools' output. No advice beyond what the tools say.

7. **Save.** Copy only the report back, then push it:
   ```bash
   cp "$W/trader/reports/YYYY-MM-DD-breakout.md" <skill>/trader/reports/
   git -C <skill>/trader add reports && git -C <skill>/trader commit -m "Breakout YYYY-MM-DD" && git -C <skill>/trader push
   ```

8. **Notify** with a push notification, under 300 characters, PASS first:
   `09:40 PASS: SYM ₹entry stop ₹s target ₹t, N sh, target-first 54%. Also blocked: 3. Re-check the entry before you say yes.`
   If none passed: `09:40: N breakouts, none passed (top reason).`
