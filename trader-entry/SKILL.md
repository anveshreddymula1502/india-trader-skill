---
name: trader-entry
description: >-
  Entry Timer for NSE stocks. Watches a setup bar by bar and tells you the
  moment to get in. Reads free Yahoo 1-minute or 5-minute bars (RELIANCE is
  read as RELIANCE.NS), builds the opening range (9:15 to 9:30 IST by
  default) and calls the entry on the first completed bar that CLOSES above
  the range high, or above a level you give it (like a 20-day high from the
  scanner), with an optional volume check. Says waiting and how far,
  triggered with the time and the price, expired (no new entries after
  14:30), or not open yet, and writes trader/entry.json for /trader-exit.
  Knows the NSE's 2026 holidays. Long side only. It never places an order.
  Use when the user says "tell me when to get in", "watch RELIANCE", "has it
  broken out", "did it break the opening range", "entry signal", "time my
  entry", "check my watchlist", or after /trader-scanner, before /trader-exit.
argument-hint: "[SYMBOL] [--setup orb|level] [--interval 5m|1m]"
---

# trader-entry

The Entry Timer turns a setup into one moment: the bar that confirms it. It
reads bars, 1-minute or 5-minute, and waits for each one to finish. A price
that pokes above the high in the middle of a bar is not an entry. A bar that
CLOSES above it is. Then it says the time and the price, writes them down for
the Exit Planner, and stops. It never buys anything. Most people who trade
intraday lose money, and a clean signal does not change that.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows, run the commands with `python` instead of `python3`: the Windows Python installer
does not create a `python3` command, and `python3` there opens the Microsoft Store instead.

```bash
python3 "${CLAUDE_SKILL_DIR}/entry.py" check RELIANCE              # 15-minute opening range, 5-minute bars
python3 "${CLAUDE_SKILL_DIR}/entry.py" check RELIANCE --write      # also save trader/entry.json
python3 "${CLAUDE_SKILL_DIR}/entry.py" check TCS --setup level --level 2540
python3 "${CLAUDE_SKILL_DIR}/entry.py" check M\&M --interval 1m --min-volume-x 1.5
python3 "${CLAUDE_SKILL_DIR}/entry.py" watch RELIANCE --until 14:30 # one line per closed bar, stops on the trigger
python3 "${CLAUDE_SKILL_DIR}/entry.py" watchlist                   # every hit in trader/watchlist.json
```

Other flags: `--or-minutes N` (default 15), `--json`, `--offline FILE` (a
saved Yahoo chart JSON, `.json` or `.json.gz`, or a folder of
`<SYMBOL>.json`), `--now "2026-11-02 09:36"` (IST) to replay a day. `watch`
with `--now` or `--offline` replays the day bar by bar without waiting.

Symbols are NSE trading symbols, as on your broker: RELIANCE, M&M,
BAJAJ-AUTO. A BSE-only stock takes its Yahoo code with `.BO`.

## What it reads and writes

| file | what |
| --- | --- |
| `trader/watchlist.json` | the scanner's hits (`hits[].symbol`), for `watchlist` |
| `trader/config.json` | `no_entries_before` (09:30) and `no_entries_after` (14:30), IST. Optional |
| Yahoo chart API | today's bars, `RELIANCE.NS`, `range=1d&interval=5m` (or `1m`): free, unofficial, can lag |
| `trader/entry.json` | with `check --write`, or when `watch` triggers: symbol, setup, status, time, bar, price, level, opening range |

## The rule

- **Opening range (orb).** The high and low of the first 15 minutes: the
  9:15, 9:20 and 9:25 five-minute bars, or fifteen 1-minute bars. The level
  to beat is the range high.
- **Level.** A price you give, like a 20-day high from `/trader-scanner`.
- **The trigger** is the first completed bar after the range that CLOSES
  above the level. A wick above is not a trigger. A close exactly at the
  level is not above it.
- **The time** is that bar's close time (the 9:30 bar closes at 9:35 AM).
  The price is its close.
- **Only closed bars count.** Yahoo's live tick, like 10:49:45, is never a bar.
- **Volume, if you want it.** `--min-volume-x 1.5` also needs the trigger
  bar's volume at 1.5 times the range bars' average. The 9:15 bar carries
  the orders matched in the 9:00 to 9:08 pre-open auction, so 1.0 is strict.
- **Time limits.** No entries before 9:30 or after 14:30 (config). 14:30
  leaves time for the trade to work before the 15:10 flat-by and the
  broker's own MIS square-off around 15:15 to 15:25.
- **What it says.** Waiting (and how far), triggered, expired, or no data.
  Before 9:15: not open yet. Before 9:30: the range is still forming.
  Weekends and NSE holidays: the market is closed.

## Steps

1. Get the symbol from the user, or run `entry.py watchlist` after
   `/trader-scanner`. Run `/trader-news SYMBOL` first: a RESULTS DUE line means
   the company reports today or on the next trading day, and the stock can gap.
2. Run `entry.py check SYMBOL`. Tell the user the status in one line.
3. To wait for it, run `entry.py watch SYMBOL --until 14:30` in the
   background, or `entry.py check SYMBOL --write` on a `/loop` every 5
   minutes. `watch` exits 0 on the trigger (it writes `trader/entry.json`)
   or 1 when the setup expires. A sleeping laptop pauses it.
4. When it triggers, say the time and the price, and that nothing was placed.
   If the trigger is more than a bar old, say that too: a late entry is a
   different trade.
5. Hand off to `/trader-exit` to set the stop and the target BEFORE anything
   is bought.

## Example: the worked example

RELIANCE, Monday 2026-11-02, 5-minute bars:

```
RELIANCE  Mon 2026-11-02 09:36 IST  opening-range breakout (15-minute range) on 5-minute bars (Yahoo, free, can lag)
Opening range 9:15-9:30: high ₹1231.60, low ₹1214.60 (3 of 3 bars).
TRIGGERED 9:35 AM at ₹1234.50: the 9:30 bar (bar 3) closed above the range high ₹1231.60 (+0.24%).
This is the moment to get in, if you take the trade. Nothing was placed.
Next: set the stop and target BEFORE you buy: /trader-exit (exit.py plan --from trader/entry.json).
```

## Rules

- Bar by bar, on free Yahoo bars. They are unofficial and can lag. Say so
  when a minute matters.
- A stock locked at its upper circuit has no sellers: a "breakout" bar there
  may not be buyable. If the bars stop changing, say so.
- A signal is information, not an order, and not a promise.
- Long side only. If the user wants a short, say that the pack plans longs only.
- One trigger per setup per day: the first close above.

## What it never does

It never places an order, never sizes a position, never sets the stop (that
is `/trader-exit`), never moves the level after the fact, and never counts a
bar that has not closed. It never runs `/trader-broker` from a background
watch: nobody is there to say yes.

## Safety

- Education and tooling, not financial advice, and not a SEBI-registered adviser or research analyst.
  SEBI's own study of FY23 found about 7 in 10 individual intraday traders in the cash market lost
  money. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"broker": "paper"`, `"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except trader-broker, and only when trader-risk passed that
  exact order today and the user typed an explicit yes for that one order in the chat; live, also
  Allow once on Claude's card because the order tool is set to "Needs approval". Never "Always allow".
- No F&O, MIS leverage (margin) or short selling unless the config allows it and the user confirms.
- Broker keys live in the MCP server's environment, never in the chat.
