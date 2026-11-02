# The evening routine

Runs every weekday at 19:00 IST (cron `30 13 * * 1-5`, UTC) as a Claude Code
cloud routine, or by hand: "follow schedules/evening.md". It reads the day's
NSE filings for every listed company, the day's bulk and block deals, and
writes one summary.

**Never place, approve, sync or flatten an order here.** Nobody is there to
say yes. Only `news.py` and `deals.py` run.

## Memory

A cloud run starts from a fresh clone, so the `trader/` folder lives in its
own **private** repo (`india-trader-data`), never in this public one. It holds
`config.json`, `watchlist.json`, `portfolio.json`, `state/` (the 90-day
announcement archive, what has been seen, a year of deals) and `reports/`.
Each run pulls it first and pushes it last, so the next run, and the next
morning on your PC (`git -C trader pull`), start from what this one saw.

## Steps

1. **Get the data.** If `trader/` is missing, clone the data repo into it:
   `git clone https://github.com/<you>/india-trader-data.git trader`.
   Otherwise `git -C trader pull --ff-only`. If neither works, stop and say
   so in the email: a run without the archive would mark everything new.

2. **Filings, whole market.**
   `python3 trader-news/news.py --market --json > /tmp/news.json`
   Filings and RESULTS DUE for every NSE stock; headlines and price moves only
   for the watchlist, the plan and the holdings. Exit code 1 means nothing
   new: that is not an error.

3. **Deals.** `python3 trader-deals/deals.py new --json > /tmp/deals.json`

4. **Write `trader/reports/YYYY-MM-DD.md`** (the IST date), in this order:
   1. **Results due.** Every `results_due` symbol meeting today or on the next
      trading day, yours first. Say plainly: don't hold an intraday trade in
      these tomorrow.
   2. **Your stocks.** Every new item that touches the watchlist, plan or
      holdings: filings, headlines (skip the ones plainly about something
      else, such as a footballer who shares the name), and any `MOVING` line.
   3. **Important filings, rest of the market** (`important: true`): results,
      takeovers and pledges, deals, legal, bonus or split, a rumour check.
      Group by kind; one line each with the symbol, what it is and the link.
      Lead with the ones a trader would act on (a results surprise, an open
      offer, a pledge invoked), not every routine outcome.
   4. **Big money.** The new bulk and block deals by ₹ crore, the top ten or
      so. Mark a broker that bought and sold the same stock as trading
      volume, not a bet. Then any insider or takeover disclosures.
   5. **One line of counts**: filings read, important ones, routine ones
      skipped. Then every `note` either tool printed, as written.

   Also write `trader/reports/latest.json`:
   `{"date", "results_due": {SYMBOL: "YYYY-MM-DD"}, "important": [SYMBOL, ...], "report": "reports/YYYY-MM-DD.md"}`.
   Facts only, from the tools' output. No buy or sell calls.

5. **Save.** `git -C trader add -A && git -C trader commit -m "Evening YYYY-MM-DD" && git -C trader push`.

6. **Email the report** to the account owner with the Gmail connector,
   subject `Trader evening: <Day DD Mon>`, the report as the body. If the
   connector is not available, say so in the report and stop there.
