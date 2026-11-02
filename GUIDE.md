# The India Trader skill: the complete guide

This guide takes you from a fresh install to a full paper trading day, step by
step, with the real output of every command. The example is a real trade:
**RELIANCE on Monday 2 November 2026**, replayed from the bars saved in
`tests/fixtures/`, so you can run every command below yourself and get the
same numbers.

Contents

1. [What this repo is](#1-what-this-repo-is)
2. [One-time setup](#2-one-time-setup)
3. [Your rules: trader/config.json](#3-your-rules-traderconfigjson)
4. [Two ways to use it](#4-two-ways-to-use-it)
5. [The trading day at a glance](#5-the-trading-day-at-a-glance)
6. [The worked example, step by step](#6-the-worked-example-step-by-step)
7. [The evening: news, results and deals](#7-the-evening-news-results-and-deals)
8. [Putting it on a schedule](#8-putting-it-on-a-schedule)
9. [Reviewing your paper record](#9-reviewing-your-paper-record)
10. [Going live with Zerodha (later, maybe)](#10-going-live-with-zerodha-later-maybe)
11. [Every file it writes](#11-every-file-it-writes)
12. [Troubleshooting](#12-troubleshooting)
13. [Safety, in one page](#13-safety-in-one-page)

---

## 1. What this repo is

Eleven Claude skills that work as one pipeline for **intraday (MIS) trading
of NSE stocks, long side only**. Each skill is a `SKILL.md` (instructions
Claude follows) plus a small standard-library Python tool (no pip installs,
no API keys).

| skill | job | tool |
| --- | --- | --- |
| `/trader-scanner` | finds charts that match a setup | `trader-scanner/scan.py` |
| `/trader-news` | NSE filings, headlines, RESULTS DUE warnings | `trader-news/news.py` |
| `/trader-entry` | the exact moment a setup triggers | `trader-entry/entry.py` |
| `/trader-exit` | stop, target and flat-by time, before you buy | `trader-exit/exit.py` |
| `/trader-timemachine` | 10,000 replays plus the setup's own history | `trader-timemachine/timemachine.py` |
| `/trader-budget` | how many shares, charges inside the max loss | `trader-budget/size.py` |
| `/trader-risk` | PASS or BLOCK against your rules | `trader-risk/check.py` |
| `/trader-broker` | your yes, then paper (or Zerodha Kite) | `trader-broker/ticket.py`, `paper.py` |
| `/trader-alerts` | rings on the stop, the target, 15:10 | `trader-alerts/alerts.py` |
| `/trader-analyst` | quarterly numbers and the latest results filing | `trader-analyst/facts.py` |
| `/trader-deals` | bulk, block, insider and takeover deals | `trader-deals/deals.py` |

How they connect: every tool reads and writes plain JSON in a `trader/`
folder, and each one reads what the one before it wrote.

```
           morning, one trade                                         while it is open
scanner -> news -> entry -> exit -> timemachine -> budget -> risk -> broker  ->  alerts + paper sync
 watchlist          entry    plan    timemachine    orders   risk    yes, fill
   .json            .json    .json      .json       .json    .json   broker.json, paper.json

           evening, on a schedule
news (keeps the announcement archive)   analyst (results)   deals (big money)
```

Three rules hold everywhere:

- **Nothing places an order without your explicit "yes"** for that one order.
- **Paper trading is the default**, and it is a real simulator: Indian brokers
  have no paper accounts.
- **Every number is in rupees, IST and NSE ticks**, and every max loss
  already includes the round trip's charges.

---

## 2. One-time setup

### 2.1 Install the tools you need

| what | why | Windows | macOS | Linux |
| --- | --- | --- | --- | --- |
| Python 3.8+ | runs every tool | `winget install Python.Python.3.13` | `brew install python` | usually installed |
| poppler | lets Claude read results PDFs | `winget install oschwartz10612.Poppler` | `brew install poppler` | `apt-get install poppler-utils` |
| Claude Code | runs the skills | already installed | | |

After installing on Windows, **quit and reopen your terminal (and VS Code, if
Claude Code runs inside it)** so the new PATH is picked up. Check:

```
python --version          # Python 3.13.x, not a Microsoft Store prompt
```

> **Windows note.** Every command in this guide and in the skills says
> `python3`. On Windows type `python` instead: the Windows installer does not
> create `python3`, and `python3` there opens the Microsoft Store.

### 2.2 Install the skills

Pick one.

**As a Claude Code plugin, from GitHub** (skills show up as
`/india-trader-skill:trader-scanner` and so on):

```
/plugin marketplace add anveshreddymula1502/india-trader-skill
/plugin install india-trader-skill@india-trader-skill
```

**As plain skills** (show up as `/trader-scanner`):

```bash
git clone https://github.com/anveshreddymula1502/india-trader-skill.git
cp -r india-trader-skill/trader-* ~/.claude/skills/
```

**To run the tools yourself**, just clone the repo and run the commands from
its folder. The `trader/` folder they create is in `.gitignore`, so your
plans and trades never get committed.

### 2.3 Check everything works

```bash
cd india-trader-skill
python3 -m unittest discover -s tests
```

```
Ran 127 tests in 1.0s
OK
```

### 2.4 Create your config and your stock list

```bash
mkdir -p trader
cp trader-budget/config.example.json trader/config.json   # then edit it: section 3
python3 trader-scanner/scan.py universe                    # the Nifty 500 -> trader/universe.txt
```

`scan.py universe --index nifty50` starts smaller; `--index all` takes every
EQ-series stock on the NSE (about 2,365).

---

## 3. Your rules: trader/config.json

The example config is a ₹1,00,000 paper account. Change the numbers to yours
**before** the first trade; every skill reads this file.

```json
{
  "budget": 100000,
  "cash_buffer_pct": 10,
  "max_position_pct": 75,
  "max_order_inr": 75000,
  "min_order_inr": 500,
  "max_loss_per_trade_inr": 1000,
  "max_daily_loss_inr": 3000,
  "max_trades_per_day": 3,
  "max_orders_per_day": 10,
  "min_reward_risk": 1.0,
  "require_stop": true,
  "no_entries_before": "09:30",
  "no_entries_after": "14:30",
  "flat_by": "15:10",
  "exchange": "NSE",
  "product": "MIS",
  "tick_size": null,
  "charges": { "brokerage_pct": 0.03, "brokerage_max": 20, "stt_sell_pct": 0.025,
               "exchange_pct": 0.00297, "sebi_per_crore": 10, "stamp_buy_pct": 0.003, "gst_pct": 18 },
  "broker": "paper",
  "paper": true,
  "paper_slippage_pct": 0.05,
  "blocked": [],
  "allow_options": false,
  "allow_margin": false,
  "allow_short": false
}
```

| key | what it does | who uses it |
| --- | --- | --- |
| `budget` | your account size in rupees | budget, risk |
| `cash_buffer_pct` | always keep this much cash unused | budget, risk |
| `max_position_pct` | the biggest share of the account one stock may take | budget, risk |
| `max_order_inr`, `min_order_inr` | order size limits | budget, risk |
| `max_loss_per_trade_inr` | **the most one trade may lose at its stop, charges included** | budget, risk |
| `max_daily_loss_inr` | the sum of all of today's max losses | risk |
| `max_trades_per_day` | entries a day | risk |
| `min_reward_risk` | target distance / stop distance must be at least this | exit (warns), budget, risk |
| `require_stop` | no stop, no trade | risk |
| `no_entries_before`, `no_entries_after` | the entry window, IST | entry, scanner, risk |
| `flat_by` | out by this time, win or lose (before the broker's MIS square-off around 15:15 to 15:25) | exit, timemachine, alerts, broker |
| `exchange`, `product` | NSE or BSE; MIS (intraday) or CNC (delivery) | budget, risk, broker |
| `tick_size` | force a tick if your broker rejects a price near a band edge | exit, risk |
| `charges` | the intraday charge schedule; `false` leaves charges out | budget, risk, paper |
| `broker`, `paper` | `"paper"` (default) or `"kite"`; live only when you set `"paper": false` | broker, risk |
| `paper_slippage_pct` | how much worse a market fill is on paper | paper |
| `blocked` | symbols you never trade | budget, risk |
| `allow_options`, `allow_margin`, `allow_short` | F&O, MIS leverage, shorts: all off | risk |

**A sensible way to choose `max_loss_per_trade_inr`:** about 1 % of the
account (₹1,000 on ₹1,00,000). `max_daily_loss_inr` about three trades' worth.

---

## 4. Two ways to use it

**A. Talk to Claude (the normal way).** In Claude Code, in the folder where
your `trader/` lives, say what you want. Claude runs the right tool, reads
the output and explains it:

| you say | Claude runs |
| --- | --- |
| "scan the Nifty for opening range breakouts" | `/trader-scanner` (scan.py orb) |
| "any news on RELIANCE before I trade it?" | `/trader-news` |
| "watch RELIANCE and tell me when it breaks out" | `/trader-entry` (entry.py watch) |
| "set my stop at the range midpoint and a 1R target" | `/trader-exit` |
| "what are the odds on this trade?" | `/trader-timemachine` |
| "how many shares?" | `/trader-budget` |
| "check it against my limits" | `/trader-risk` |
| "place it on paper" | `/trader-broker` (asks you yes or no first) |
| "how were Marico's results?" | `/trader-analyst` |
| "who bought big today?" | `/trader-deals` |

**B. Run the tools yourself.** Every step below shows the command. Add
`--json` to any of them for machine-readable output, `--now "2026-11-02
09:36"` to pin the clock (IST) and `--offline FILE` to replay saved data.

---

## 5. The trading day at a glance

All times IST. The NSE pre-open auction runs 9:00 to 9:08; the market is open
9:15 to 15:30.

| time | what to do | command |
| --- | --- | --- |
| evening before / 8:30 | daily setups, news on the hits | `scan.py daily`, `news.py` |
| 9:15 to 9:30 | do nothing: the 15-minute opening range is forming | |
| 9:35 onward | opening-range breakouts so far | `scan.py orb` |
| right after | news on the stock you pick: no RESULTS DUE? | `news.py --symbols SYM` |
| | the trigger | `entry.py check SYM --write` |
| | stop, target, flat-by | `exit.py plan --write` |
| | the odds | `timemachine.py run --write` |
| | the size | `size.py --write` |
| | the rules | `check.py` |
| | the ticket, your yes, the paper fill | `ticket.py show`, `approve`, `paper.py place` |
| | the alerts | `alerts.py add --from-plan` |
| while open | every few minutes | `paper.py sync`, `alerts.py check` |
| 14:30 | no new entries after this | |
| 15:10 | anything still open is closed | `paper.py sync` (paper does it) |
| after 15:30 | the record; the evening tools | `paper.py status`, `news.py`, `deals.py new` |

---

## 6. The worked example, step by step

To replay this exact day, the commands below use the saved bars:

```bash
F=tests/fixtures
C=$F/trader-broker/RELIANCE-60d5m.json.gz
```

Live, you leave out `--offline` and `--now`: the tools read Yahoo and the
real clock.

### Step 1. 9:36 AM: scan for opening-range breakouts

The opening range is the high and low of the first 15 minutes (the 9:15,
9:20 and 9:25 five-minute bars). A hit is the first completed bar after it
that **closes** above the range high.

```bash
python3 trader-scanner/scan.py orb --offline $F/trader-scanner/nifty50-5m-2026-11-02.json.gz --now "2026-11-02 09:36"
```

```
Opening-range breakout scan, Mon 2026-11-02 9:36 AM IST: 15-minute range (9:15 to 9:30 AM), 5-minute bars, Yahoo.
Fetched 50 of 50 charts; 50 usable; 14 candidates, 14 confirmed with real highs and lows.
5 of 50 charts closed above their opening-range high by 9:36 AM:
   9:35 AM  COALINDIA      ₹399.00  range 395.35 to 398.60  +0.10% over
   9:35 AM  HINDUNILVR   ₹1,894.00  range 1,865.60 to 1,891.70  +0.12% over
   9:35 AM  LT           ₹3,903.00  range 3,873.00 to 3,901.70  +0.03% over
   9:35 AM  MAXHEALTH      ₹896.80  range 864.55 to 893.00  +0.43% over
   9:35 AM  RELIANCE     ₹1,234.50  range 1,214.60 to 1,231.60  +0.24% over
Wrote trader/watchlist.json (mode orb, 5 hits).
```

**Read it as:** five charts matched the rule. A scan is a list of charts, not
a list of buys. We pick RELIANCE.

### Step 2. Check the news first

```bash
python3 trader-news/news.py --symbols RELIANCE
```

The line you are looking for is **RESULTS DUE**. If it says the company
reports today or on the next trading day, skip the trade or accept that the
stock can gap past any stop. (Section 7 shows a full news run.)

### Step 3. The entry: has it really triggered?

Before 9:30 the range is still forming, and the tool says so:

```bash
python3 trader-entry/entry.py check RELIANCE --offline $C --now "2026-11-02 09:27"
```

```
Opening range 9:15-9:30: high ₹1228.10, low ₹1214.60 (2 of 3 bars, still forming).
RANGE FORMING  2 of 3 range bars closed; the range is set at 9:30.
The 9:25 bar is still forming (₹1229.90 so far, closes 9:30 AM); it does not count until it closes.
```

At 9:36:

```bash
python3 trader-entry/entry.py check RELIANCE --offline $C --now "2026-11-02 09:36" --write
```

```
Opening range 9:15-9:30: high ₹1231.60, low ₹1214.60 (3 of 3 bars).
TRIGGERED 9:35 AM at ₹1234.50: the 9:30 bar (bar 3) closed above the range high ₹1231.60 (+0.24%).
This is the moment to get in, if you take the trade. Nothing was placed.
Wrote trader/entry.json (status triggered).
```

Live, instead of checking by hand, let it watch: `entry.py watch RELIANCE
--until 14:30` prints one line per closed bar and stops on the trigger.

### Step 4. The exit plan: decided before you buy

```bash
python3 trader-exit/exit.py plan --stop or-mid --target 1R --write
```

```
Exit plan: RELIANCE long, Mon 2026-11-02, opening-range breakout on 5-minute bars
  Entry         ₹1,234.50 at 9:35 AM (bar 3)
  Stop          ₹1,223.10  opening-range midpoint: (₹1,231.60 + ₹1,214.60) / 2 = ₹1223.1
  Target        ₹1,245.90  1R (one times the risk)
  Risk a share  ₹11.40 (0.92% of the entry)
  Reward:risk   1.0
  Flat by       15:10 IST, win or lose: an intraday (MIS) trade, no overnight hold
Wrote trader/plan.json.
```

- **Stop options:** `or-mid` (default), `or-low`, `price:1220`, `pct:1`, `atr:1.5`.
- **Target options:** `2R` (default), `1R`, `1.5R`, `price:1250`.
- Prices are rounded to the **NSE tick** for the price band (₹0.10 for
  RELIANCE), the stop down and the target to the nearest tick, so the
  exchange will accept them.

### Step 5. The time machine: what are the odds?

```bash
python3 trader-timemachine/timemachine.py run --offline $F/trader-timemachine/RELIANCE-60d5m.json.gz --write
```

```
RELIANCE buy, Monday 2026-11-02: entry 1234.50 at 9:35 AM (bar 3), stop 1223.10, target 1245.90 (1R, risk 11.40 a share).
10,000 replays of the rest of the session, 9:35 AM to 3:10 PM (67 five-minute bars), seed 19.
Each bar is drawn whole from RELIANCE's own 5-min bars at the same time of day (+-2 bars) over its last 58 full sessions (2026-08-06 to 2026-10-30).

  target first   26.4 %
  stop first     32.9 %
  neither        40.7 %   still open at 3:10 PM
  green          44.9 %   target first, or above the entry at 3:10 PM

  Price at 3:10 PM: median 1232.92, 90 % of replays between 1215.37 and 1251.72.
  Average R: -0.087 (R = the 11.40 risk: +1R at the target, -1R at the stop).

History: the same rule (15-min opening range, stop at the opening-range midpoint, 1R target) on each of those 58 real sessions fired 28 times: 13 target, 11 stop, 4 neither. Average R -0.000.

Leans toward the stop: target first 26.4 % vs stop first 32.9 %.
```

**How to read it.**

- At 1R you need the target to come first more often than the stop just to
  break even. Here it was the other way round: 26.4 % against 32.9 %.
- The 58 real past sessions of the same rule: 13 wins, 11 losses, 4 neither,
  average about zero. **No edge.**
- Four in ten replays reached neither by 15:10: the flat-by decides those.

The fan chart shows the spread of the 2,000 paths (`timemachine.py chart --from trader/timemachine.json`):

```
  1245.90 |--------------......................................................  target
          | ....:::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
  1234.50 |********************************************************************  entry
          | .::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::
  1223.10 |---------...........................................................  stop
           9:35                              12:25                         3:10
* median   : middle half of the paths   . 90 % of the paths   - stop and target
```

This is the moment to decide whether you want the trade at all. The tool
reports odds; it never says buy. (In this example we take it, to show the
rest of the pipeline.)

### Step 6. The size: how many shares?

```bash
python3 trader-budget/size.py --write
```

```
Limits (whole shares; the smallest one wins):
  max loss      ₹1,000 max loss / 11.40 risk a share, with charges              80 shares
  position cap  75% of ₹1,00,000 = ₹75,000 / 1234.50                            60 shares  <- binds
  max order     ₹75,000 / 1234.50                                               60 shares
  cash          budget ₹1,00,000 minus the ₹10,000 buffer = ₹90,000 / 1234.50    72 shares

Size: 60 shares of RELIANCE = ₹74,070 at 1234.50.
Max loss at the stop: 60 x 11.40 = ₹684, plus ₹73.11 charges = ₹757.11.
At the target: ₹610.50 after ₹73.50 charges.

Proposed bracket order (nothing has been placed):
  buy 60 RELIANCE on NSE, MIS, market, day
  then a stop-loss sell (SL-M) at 1223.10 and a target sell (LIMIT) at 1245.90
Wrote 1 proposed bracket order to trader/orders.json
```

**The sizing rule:** the biggest whole number of shares that fits all four
limits. Here the position cap (75 % of the account) binds at 60 shares, so
the real max loss is ₹757.11, under your ₹1,000. Charges (brokerage, STT,
exchange fee, SEBI fee, stamp duty, GST) are about ₹73 for this round trip:
a tenth of the loss, which is why they sit inside the max loss.

### Step 7. The risk check: PASS or BLOCK

```bash
python3 trader-risk/check.py
```

```
PASS  #1 buy RELIANCE 60 shares, entry
          entry 1234.50 (the plan's entry), stop 1223.10, target 1245.90: risk 11.40 a share
          max loss ₹757.11 with charges (limit ₹1,000), reward:risk 1.00 (min 1)
          today before this: 0 of 3 trades, ₹0 of ₹3,000 daily loss

1 passed, 0 blocked at 2026-11-02 09:36 IST. Cash after the passed orders: ₹25,930 (paper account).
```

What a BLOCK looks like (the same order at 14:35, and again after it was
already traded):

```
        - window: no new entries after 14:30 IST (it is 14:35)
        - duplicate: a buy RELIANCE was already placed today
```

A BLOCK is final for that order. The fix is a different order or different
rules in your config, never an override.

### Step 8. The ticket and your yes

```bash
python3 trader-broker/ticket.py show
```

```
ORDER 1 of 1, PAPER, paper trading (paper.py, no broker)
  BUY 60 RELIANCE (NSE MIS), market, good for today
  stop-loss 1223.10
  target 1245.90
  max loss about ₹757.11 if the stop fills at 1223.10, charges included (it can fill worse in a fast market)
  why: opening-range breakout on RELIANCE: 60 shares, bound by your position cap (60 x 11.40 + ₹73.11 charges = ₹757.11 at the stop)
  READY: trader-risk PASS, waiting for your yes
  Reply "yes" to place this one order, or "no" to skip it.
```

You reply **yes**. Your reply is recorded word for word:

```bash
python3 trader-broker/ticket.py approve --index 1 --reply "yes"
```

```
Recorded your yes for order 1: BUY 60 RELIANCE (NSE MIS), market, good for today / stop-loss 1223.10 / ...
Now fill it on paper: paper.py place --index 1
```

Replies that are **not** a yes: "ok", "sure", "go", "yes to all", "yes but
wait", a yes that names a different stock or quantity. The tool refuses
them and Claude must ask again.

### Step 9. The paper fill

```bash
python3 trader-broker/paper.py place --index 1 --interval 5m --offline $C
```

```
PAPER PAPER-20261102-1: bought 60 RELIANCE at 1235.20 (last 1234.50 + 0.05% slippage, on the tick) (09:35 IST), charges ₹28.51.
Paper legs at the broker: stop-loss SL-M sell at 1223.10, target LIMIT sell at 1245.90; flat by 15:10 IST.
```

A market buy fills 0.05 % worse than the last price, rounded up to the tick:
₹1,234.50 becomes ₹1,235.20. That is ₹42 on 60 shares, the kind of cost a
real fill has. Live you would use 1-minute bars (the default, without
`--interval 5m`).

### Step 10. The alerts

```bash
python3 trader-alerts/alerts.py add --from-plan
```

```
Added reliance-plan-stop:   ... "type": "stop", "price": 1223.1 ...
Added reliance-plan-target: ... "type": "target", "price": 1245.9 ...
Added reliance-flat-by:     ... "type": "time", "at": "15:10" ...
```

`alerts.py check` (every few minutes) rings once when one is hit. An alert
is information, not an order.

### Step 11. While it is open: sync

```bash
python3 trader-broker/paper.py sync --interval 5m --offline $C --now "2026-11-02 10:10"
```

```
PAPER PAPER-20261102-1 RELIANCE: still open at 10:10 IST (stop 1223.10, target 1245.90).
```

```bash
python3 trader-broker/paper.py sync --interval 5m --offline $C --now "2026-11-02 10:31"
```

```
PAPER RELIANCE: sold 60 at 1245.90 (target) at 10:25 IST. Gross ₹642, charges ₹73.51, net ₹568.49.
```

How `sync` decides, bar by bar from the fill: the **stop first** (if a bar's
low reaches it; at the bar's open if it gapped through, minus slippage),
then the **target** (a LIMIT, filled at its price), and at **15:10**
anything still open is sold at that bar's open, minus slippage. A bar that
touches both stop and target counts as the stop.

### Step 12. The day's record

```bash
python3 trader-broker/paper.py status
python3 trader-broker/ticket.py log
```

```
PAPER RELIANCE: sold 60 at 1245.90 (target) at 10:25 IST. Gross ₹642, charges ₹73.51, net ₹568.49.
1 closed: 1 at the target, 0 at the stop, 0 at the flat-by, 0 flattened. 1 of 1 made money after charges; charges paid ₹73.51.
Net paper P&L, closed positions, after estimated charges: ₹568.49.

2026-11-02T09:36:00+05:30  #1 approved  BUY 60 RELIANCE (NSE MIS), market ... reply "yes"
2026-11-02T09:36:00+05:30  #1 placed    BUY 60 RELIANCE (NSE MIS), market ... max loss ₹757.11 id PAPER-20261102-1
2026-11-02T09:36:00+05:30     filled    BUY 60 RELIANCE at 1235.20
2026-11-02T10:31:00+05:30     filled    SELL 60 RELIANCE at 1245.90
1 placed today.
```

`trader/portfolio.json` now holds ₹1,00,568.49 of cash and no positions.

**The honest summary of this example:** the trade won, but the time machine
said the setup had no edge on RELIANCE, and the stock was having an unusual
+11.6 % results day. One winning trade proves nothing. The record over many
trades (section 9) is what counts.

### If you have to get out early

```bash
python3 trader-broker/ticket.py flatten --symbol RELIANCE    # writes a market sell ticket
python3 trader-risk/check.py                                 # an exit is never blocked by the window
python3 trader-broker/ticket.py show                         # then your yes, then:
python3 trader-broker/paper.py place --index 1               # sells and cancels the paper legs
```

---

## 7. The evening: news, results and deals

### News (run it daily: it keeps the archive the other two use)

```bash
python3 trader-news/news.py --symbols RELIANCE MARICO
```

```
MARICO     ₹798.55 -0.18% vs yesterday's close ₹800.00 at 15:29 IST
RELIANCE   ₹1,300.00 +11.60% vs yesterday's close ₹1,164.90 at 15:29 IST  MOVING

  2026-11-02 21:37 IST  MARICO     Business Standa Marico's Q2 net profit rises 31% to ₹550 crore on strong volume growth
      tags: earnings  https://news.google.com/...
  2026-11-02 20:34 IST  RELIANCE   TradingView     Massive surge! Reliance Industries shares up 12% after Q2; ...
      tags: earnings  https://news.google.com/...
! 2026-11-02 15:40 IST  MARICO     NSE filing      Outcome of Board Meeting: Please find enclosed outcome of the Board Meeting held on November 2, 2026.
      tags: results  https://nsearchives.nseindia.com/corporate/marico_02112026153942_Outcome.pdf
```

- `MOVING`: 3 % or more from yesterday's close.
- `!`: a filing that tends to move a stock (results, deals, takeover or
  pledge, legal, bonus or split, the exchange asking about a rumour).
- **RESULTS DUE** prints at the very top when a company's board meets on
  results today or on the next trading day, for example:
  `RESULTS DUE THU 05 NOV  RENOL: board meeting on results on the next trading day. Anything held past today is held into them.`

Each run shows only what is new since the last one.

### Results: the analyst

```bash
python3 trader-analyst/facts.py MARICO
```

```
Marico Limited (MARICO), NSE. ₹ crore except EPS (₹). Source: Yahoo Finance fundamentals (unofficial, can lag; consolidated or standalone not stated).

quarter end fiscal      revenue  rev yoy   gross    oper     net   net prof  EPS dil EPS yoy
2026-06-30  Q1 FY27       3,957   +22.9%   46.6%   19.3%   15.9%        630     4.85  +24.7%
2026-03-31  Q4 FY26       3,333        -   44.9%   13.8%   11.7%        391     3.03       -
...
Latest results filing on the NSE, 2026-11-02 15:40 IST: Outcome of Board Meeting
  period: Q2 FY27 2026-09-30 (assumed from the filing date)
  saved to trader/filings/MARICO-marico_02112026153942_Outcome.pdf

NOTE: Yahoo does not have the Q2 FY27 quarter (ending 2026-09-30) yet: the numbers above stop at 2026-06-30. Read the filing: trader/filings/MARICO-marico_02112026153942_Outcome.pdf
```

When the NOTE appears, ask Claude to read the saved PDF. From that filing
(consolidated, ₹ crore):

| | Q2 FY27 | Q1 FY27 | Q2 FY26 | vs a year ago |
| --- | --- | --- | --- | --- |
| Revenue from operations | 3,897 | 3,957 | 3,450 | +13.0 % |
| Net profit | 558 | 652 | 432 | +29.2 % |
| Diluted EPS (₹) | 4.24 | 4.85 | 3.24 | +30.9 % |

Yahoo's older figures differ slightly from the filing's (restatements,
different profit lines): never mix the two in one comparison.

### Big money: the deals

```bash
python3 trader-deals/deals.py today
```

```
NSE deals for 2026-11-02: 87 bulk (₹1,234.97 cr), 0 block (₹0.00 cr).
  2026-11-02 bulk  EDELALTS     BUY       806,167 @   1,679.75 = ₹   135.42 cr  HDFC MUTUAL FUND
  2026-11-02 bulk  EDELALTS     BUY       700,000 @   1,691.80 = ₹   118.43 cr  CARNELIAN ASSET MANAGEMENT ...
  2026-11-02 bulk  RATNAVEER    SELL    1,600,595 @     376.41 = ₹    60.25 cr  ARIHANT CAPITAL MARKETS LIMITED
  2026-11-02 bulk  RATNAVEER    BUY     1,569,808 @     377.20 = ₹    59.21 cr  ARIHANT CAPITAL MARKETS LIMITED
```

- A **bulk deal** is one client trading more than 0.5 % of a company's shares
  in a day; a **block deal** is a single trade of ₹25 crore or more in the
  block windows.
- The last two lines are one broker on both sides of the same stock: trading
  volume, not a bet.
- Search the kept history: `deals.py symbol RELIANCE`, `deals.py client "hdfc mutual"`,
  `deals.py disclosures --days 7` (insider and takeover filings).
- The NSE files hold one day, so history starts the day you start running it.

---

## 8. Putting it on a schedule

Inside Claude Code, `/loop` repeats a prompt on an interval while the session
is open:

```
/loop 5m run paper.py sync and alerts.py check, and tell me only if something changed
```

For the evening jobs there is a ready routine, `schedules/evening.md`: every
weekday at 19:00 IST it reads the day's NSE filings for **every** listed
company (`news.py --market`), the new bulk and block deals (`deals.py new`),
and writes `trader/reports/YYYY-MM-DD.md`: results due tomorrow, your stocks,
the important filings across the market, the big deals. It can email it too.

To run it in the cloud (your PC can be off), it needs a memory, because a
cloud run starts from a fresh clone:

1. Make a **private** GitHub repo, say `india-trader-data`, and make your
   `trader/` folder a clone of it (`trader/` is ignored by this repo, so
   nothing leaks into it):
   ```bash
   cd trader && git init -b main && git add -A && git commit -m "Start"
   git remote add origin https://github.com/<you>/india-trader-data.git && git push -u origin main
   ```
2. At claude.ai, connect GitHub (both repos) and, for the email, Gmail.
3. Ask Claude: *"/schedule a routine every weekday at 19:00 IST (cron
   `30 13 * * 1-5`) on india-trader-skill and india-trader-data: follow
   schedules/evening.md"*. Run it once by hand first: NSE and Yahoo can
   refuse cloud addresses, and then the same routine runs on your PC instead.

Two more routines use the same data repo and only ever add a report to it:

| routine | when (IST) | cron (UTC) | what you get |
| --- | --- | --- | --- |
| `schedules/morning.md` | 08:45 | `15 3 * * 1-5` | `scan.py daily` plus news on the hits: today's watchlist, results skipped |
| `schedules/breakout.md` | 09:40 | `10 4 * * 1-5` | `scan.py orb`, then entry, exit plan, odds, size and risk check on each hit: the ones that PASS |

A breakout notification is a candidate, not an order. A cloud run starts a
few minutes late, so re-run `entry.py check` on your PC, build the plan there
and say yes there. The cloud's risk check cannot see trades you have not
pushed; yours can.

Each morning, `git -C trader pull` brings last night's report and state down
before you scan.

What should run when:

| when | what |
| --- | --- |
| while a paper trade is open, every 2 to 5 minutes | `paper.py sync`, `alerts.py check` |
| every weekday evening | `news.py` (keeps the archive), `deals.py new` |
| before the open | `scan.py daily`, then `news.py` on the hits |

Scheduled tasks never place orders: nobody is there to say yes. `paper.py
sync` only moves orders you already approved.

---

## 9. Reviewing your paper record

After three or four weeks of paper trading:

```bash
python3 trader-broker/paper.py status --all
```

```
N closed: T at the target, S at the stop, F at the flat-by, X flattened. W of N made money after charges; charges paid ₹...
Net paper P&L, closed positions, after estimated charges: ₹...
```

Questions to answer honestly before risking real money:

1. **Is the net positive after charges and slippage?** If not, live will be worse.
2. **How many trades?** Twenty is a start; fewer than that is noise.
3. **Did the time machine's odds match what happened?** If you kept taking
   "leans toward the stop" trades, the record will show it.
4. **Did you follow the plan every time?** No moved stops, no late entries,
   out by 15:10.
5. **What did charges cost you in total?** Small targets on big positions
   can turn into a business of paying brokerage.

Remember that paper is still kinder than reality: no queue, no partial fills,
no impact from your own order.

---

## 10. Going live with Zerodha (later, maybe)

Only if section 9 says yes. The pack is ready for Zerodha's Kite MCP server,
but live needs more than a config change:

1. **Self-host the Kite MCP server** (github.com/zerodha/kite-mcp-server) with
   your own Kite Connect app. The hosted `mcp.kite.trade` can read your
   account and prices but leaves out the tools that place orders.
2. **Log in through the server's link, in the browser.** API keys and logins
   never go in the chat.
3. **Set the order tools to "Needs approval"** in Claude: `place_order`,
   `modify_order`, `cancel_order`. Never "Always allow".
4. In `trader/config.json`: `"broker": "kite"`, and only when you are sure,
   `"paper": false`.
5. **Start with one share.**

With Kite, `ticket.py show` prints the exact calls. Zerodha has no equity
bracket orders and its GTTs do not take MIS positions, so one trade is
three orders:

```
entry (now):                      place_order {"variety": "regular", "exchange": "NSE", "tradingsymbol": "RELIANCE",
                                    "transaction_type": "BUY", "quantity": 60, "product": "MIS",
                                    "order_type": "MARKET", "validity": "DAY"}
stop-loss (after the entry fills): place_order {... "transaction_type": "SELL", "order_type": "SL-M", "trigger_price": 1223.1}
target (after the entry fills):    place_order {... "transaction_type": "SELL", "order_type": "LIMIT", "price": 1245.9}
```

When one exit leg fills, **cancel the other** (`cancel_order`), or it can
fill against a position you no longer have. Each call shows Claude's
"Allow once / Deny" card. Record what happened with `ticket.py result
--index 1 --status placed --broker-id <order_id>` and each fill with
`ticket.py fill`.

---

## 11. Every file it writes

All inside `trader/` in the folder you work in (never committed: it is in
`.gitignore`).

| file | written by | what |
| --- | --- | --- |
| `config.json` | you | your rules (section 3) |
| `universe.txt` | scanner | the symbols to scan |
| `watchlist.json` | scanner | the scan's hits |
| `entry.json` | entry | the trigger: time, price, opening range |
| `plan.json` | exit | entry, stop, target, tick, flat-by |
| `timemachine.json` | timemachine | replays, history, verdict |
| `orders.json` | budget, `ticket.py flatten` | the proposed order(s) |
| `prices.json` | alerts | delayed quotes for sizing and risk |
| `portfolio.json` | broker | cash and positions |
| `alerts.json` | alerts | your alert rules |
| `metrics.json` | analyst `--metrics` | one row of numbers per company |
| `filings/` | analyst | saved results PDFs |
| `reports/` | the evening routine | one summary a day, and `latest.json` |
| `state/risk.json` | risk | today's verdicts, by order fingerprint |
| `state/broker.json` | broker | every yes, no, placed and filled, append only |
| `state/paper.json` | paper | the paper book: open legs and closed P&L |
| `state/alerts.json` | alerts | which alerts rang |
| `state/news.json` | news | what you have seen |
| `state/announcements.json` | news, analyst, deals | 90 days of NSE announcements |
| `state/deals.json` | deals | a year of bulk and block deals |
| `state/equity_l.csv` | news, analyst, deals | NSE's equity list, cached a day |

To start a fresh paper account, delete `trader/portfolio.json` and
`trader/state/` (keep `config.json`).

---

## 12. Troubleshooting

| you see | why | fix |
| --- | --- | --- |
| `python3` opens the Microsoft Store | Windows has no `python3` command | use `python` |
| `python` opens the Microsoft Store | the terminal still has the old PATH | quit and reopen the terminal (and VS Code) |
| Claude cannot read a results PDF | poppler missing or PATH not reloaded | install poppler, restart Claude Code |
| garbled `₹` | an old console code page | the tools switch to UTF-8 themselves; in your own scripts set `PYTHONIOENCODING=utf-8` |
| `NOT READY: trader-risk has not checked these orders` | the order changed or was never checked | run `check.py` again |
| `format: ... is not on the ₹0.10 tick` | a hand-edited price | let `exit.py` set prices, or set `"tick_size"` |
| `window: no new entries after 14:30` | the entry window | by design; change `no_entries_after` if you must |
| `only N full session(s) ... from 9:15 to 3:30 PM` in the time machine | Yahoo leaves the 15:20 and 15:25 bars empty | replay to your flat-by (the default), or `--until 15:15` |
| `Yahoo did not answer (HTTP 429)` | rate limited | wait a minute; the tools already back off once |
| `No results filing ... in the last 90 days` | the archive started recently | run `news.py` daily from now on |
| `RANGE FORMING` / `NOT OPEN YET` | before 9:30 / before 9:15 | wait |
| `MARKET CLOSED ... NSE holiday` | an NSE holiday | the 2026 list is built in; 2027 is added when NSE publishes it |
| `order N has no yes recorded today` | `paper.py place` before your yes | `ticket.py approve` first |

---

## 13. Safety, in one page

- **Not financial advice.** The pack reads public data and does arithmetic.
  It is not a SEBI-registered adviser or research analyst. SEBI's own study
  of FY23 found about 7 in 10 individual intraday traders in the cash
  market lost money.
- **No yes, no order.** Only `/trader-broker` can lead to an order, only
  after `/trader-risk` passed that exact order today and you typed an
  explicit yes for it. Live, also Claude's own "Allow once" card.
- **Paper first**, with slippage and charges, and treat a paper profit as a
  ceiling.
- **A stop is a plan, not a guarantee:** a gap, a circuit or a fast market can
  fill it far worse.
- **Out by 15:10.** Brokers square off MIS positions themselves around 15:15
  to 15:25, at market, often for a fee.
- **Not checked yet:** price bands (circuits) and the ASM / GSM surveillance
  lists. Look at them on your broker's app before you say yes.
- **The data is free and unofficial** (Yahoo, Google News). The company's own
  NSE filing is the primary source.
- **Taxes:** intraday equity profits and losses are speculative business
  income in India. Nothing here is tax advice.
