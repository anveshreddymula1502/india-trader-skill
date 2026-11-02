---
name: trader-scanner
description: >-
  Chart Scanner for the NSE. Scans the Nifty 500 (or the Nifty 50 / 100 /
  200, or every EQ-series stock on the NSE) for setups: opening-range
  breakouts after 9:30 IST on 5-minute bars, and before the open, daily
  setups from closes (20-day closing-high breakouts, bull flags, reclaims of
  the 20-day average, oversold, oversold bounces). Builds the list from
  niftyindices.com and NSE's EQUITY_L.csv (BE / BZ trade-for-trade stocks
  are out), reads free Yahoo bars 20 symbols a request (RELIANCE.NS), and
  writes trader/watchlist.json for trader-entry. A scan is a list of charts,
  not a list of stocks to buy. Use when the user says "scan the market",
  "what's breaking out", "find setups", "scan the Nifty", "opening range
  breakouts", "pre-market scan", "what's oversold", or to start the day.
argument-hint: "[universe|daily|orb] [--index nifty500|all] [--at HH:MM]"
---

# trader-scanner

The Chart Scanner looks at hundreds of charts so the user does not have to,
and returns the few that match a rule. It finds charts, not trades: what
comes next is `/trader-entry` on one of them, and the user's own judgment.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows, run the commands with `python` instead of `python3`: the Windows Python installer
does not create a `python3` command, and `python3` there opens the Microsoft Store instead.

```bash
python3 "${CLAUDE_SKILL_DIR}/scan.py" universe                    # the Nifty 500 -> trader/universe.txt
python3 "${CLAUDE_SKILL_DIR}/scan.py" universe --index all        # every EQ-series stock (about 2,300)
python3 "${CLAUDE_SKILL_DIR}/scan.py" daily                       # before 9:15: daily setups
python3 "${CLAUDE_SKILL_DIR}/scan.py" orb                         # after 9:35: opening-range breakouts so far
python3 "${CLAUDE_SKILL_DIR}/scan.py" orb --at 09:45 --symbols RELIANCE,TCS,INFY
```

Other flags: `--watchlist FILE`, `--limit N`, `--min-price` (₹50),
`--min-volume` (500,000 shares for daily), `--max-confirm` (200),
`--or-minutes` (15), `--show N`, `--json`, `--offline PATH`, `--now` (IST).

## What it reads and writes

| file | what |
| --- | --- |
| niftyindices.com | `ind_nifty500list.csv` (and 50 / 100 / 200): the index's constituents |
| NSE archives | `EQUITY_L.csv`: every listed equity; EQ series kept |
| Yahoo spark / chart | 5-minute bars for `orb`, 3 months of daily closes for `daily` |
| `trader/universe.txt` | one `SYMBOL|Name` a line |
| `trader/watchlist.json` | the hits, for `/trader-entry watchlist` |

## The rules

- **orb**: the range is 9:15 to 9:30 (15 minutes). A hit is the first
  completed 5-minute bar after it to CLOSE above the range high. Stage 1
  reads closes for everything; stage 2 confirms the candidates with real
  highs and lows. A chart with a missing bar (a halt, a circuit lock, a gap
  in Yahoo's data) is left out. Not after 14:30 (no new entries).
- **daily**: from complete daily closes only (today's bar is dropped until
  the close): breakout_20d, bull_flag, reclaim_ma20, oversold (RSI 14 under
  30), oversold_bounce.

## Example: the worked example

```
Opening-range breakout scan, Mon 2026-11-02 9:45 AM IST: 15-minute range (9:15 to 9:30 AM), 5-minute bars, Yahoo.
Fetched 50 of 50 charts; 50 usable; 30 candidates, 30 confirmed with real highs and lows.
14 of 50 charts closed above their opening-range high by 9:45 AM:
   9:35 AM  COALINDIA      ₹399.00  range 395.35 to 398.60  +0.10% over
   ...
   9:35 AM  RELIANCE     ₹1,234.50  range 1,214.60 to 1,231.60  +0.24% over
```

## Steps

1. Once: `scan.py universe` (or `--index nifty50` to start small).
2. Before the open: `scan.py daily`. After 9:35: `scan.py orb`.
3. Show the top hits. Say plainly that a hit is a chart that matched a rule.
4. The user picks one: `/trader-entry SYMBOL`.

## What it never does

It never ranks stocks as buys, never places or sizes anything, and never
scans F&O contracts.

## Safety

- Education and tooling, not financial advice, and not a SEBI-registered adviser or research analyst.
  SEBI's own study of FY23 found about 7 in 10 individual intraday traders in the cash market lost
  money. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"broker": "paper"`, `"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except trader-broker, and only when trader-risk passed that
  exact order today and the user typed an explicit yes for that one order in the chat; live, also
  Allow once on Claude's card because the order tool is set to "Needs approval". Never "Always allow".
- No F&O, MIS leverage (margin) or short selling unless the config allows it and the user confirms.
- Yahoo's endpoints are free, unofficial and can lag; check anything that matters on your broker.
