---
name: trader-timemachine
description: >-
  Time Machine for NSE intraday trades. Replays every possible outcome of a
  trade before you risk a rupee: 10,000 simulated sessions plus every past
  time the setup fired. Takes the plan from trader-exit (entry, stop,
  target), rebuilds the rest of the day from the stock's own 5-minute bars
  over its last ~60 sessions (Yahoo, RELIANCE.NS), walks each replay bar by
  bar to the 15:10 flat-by (stop checked first), and re-runs the same
  opening-range rule on every one of those real sessions. Reports target
  first, stop first, neither, the price at the flat-by, average R, an ASCII
  fan chart and a one-line verdict. Seeded, so anyone can repeat it. Use when
  the user says "what are the odds", "replay it", "backtest this", "time
  machine", "simulate the trade", "is this a good setup", or after
  /trader-exit and before /trader-budget.
argument-hint: "[--seed N] [--replays N] [--until HH:MM]"
---

# trader-timemachine

Before a rupee is at risk, the Time Machine asks the stock's own recent past
how this trade tends to end. It is a reality check, not a forecast: the next
session can do what the last sixty never did (results, a block deal, a
circuit, a headline).

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows, run the commands with `python` instead of `python3`: the Windows Python installer
does not create a `python3` command, and `python3` there opens the Microsoft Store instead.

```bash
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run                    # trader/plan.json, 10,000 replays, seed 19
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --write            # also save trader/timemachine.json
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" chart                  # ASCII fan chart
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --symbol RELIANCE --date 2026-11-02 --entry 1234.50 \
    --stop 1223.10 --target 1245.90 --entry-time "9:35 AM"
```

Other flags: `--seed`, `--replays`, `--window` (draw from the same time of
day plus or minus N bars, default 2), `--until HH:MM`, `--json`,
`--offline FILE` (a saved 60-day 5-minute chart), `--now` (IST).

## How it works

1. One request: 60 days of 5-minute bars. The pool is every session before
   the plan's day with every bar from 9:15 to the `--until` bar (default:
   the plan's flat-by, 15:10). Yahoo leaves the NSE's 15:20 and 15:25 bars
   empty on most days, so a replay to the 15:30 close finds too few sessions
   and says so; the flat-by is the honest horizon for an MIS trade anyway.
2. Each replay starts at the entry and draws each later bar whole, as ratios
   to the previous close, from the same time of day in a past session.
3. Stop first, then target, in every bar: a bar that touches both is a loss.
4. History: the plan's own rule (same range, stop rule, target R, stops on
   the NSE tick) on every pooled session: how often it fired and how it ended.
5. The verdict compares the target's share of the replays that hit one side
   with the break-even share at the plan's R (50 % at 1R, 33 % at 2R).

## Example: the worked example

```
RELIANCE buy, Monday 2026-11-02: entry 1234.50 at 9:35 AM (bar 3), stop 1223.10, target 1245.90 (1R, risk 11.40 a share).
10,000 replays of the rest of the session, 9:35 AM to 3:10 PM (67 five-minute bars), seed 19.
  target first   26.4 %
  stop first     32.9 %
  neither        40.7 %   still open at 3:10 PM
History: the same rule on each of those 58 real sessions fired 28 times: 13 target, 11 stop, 4 neither.
Leans toward the stop: target first 26.4 % vs stop first 32.9 %.
```

That day the target filled at 10:25. One day is one draw; the odds were
close to even, and leaned the other way. That is the point of looking first.

## Steps

1. After `/trader-exit --write`, run `timemachine.py run`.
2. Tell the user the three numbers (target first, stop first, neither), the
   history line and the verdict, in plain words. Offer the fan chart.
3. Say plainly that it is built from the last 60 sessions and is not a
   prediction. Then `/trader-budget`, if they still want the trade.

## What it never does

It never places an order, never changes the plan, and never calls a trade
good or bad: it reports odds from the stock's own past.

## Safety

- Education and tooling, not financial advice, and not a SEBI-registered adviser or research analyst.
  SEBI's own study of FY23 found about 7 in 10 individual intraday traders in the cash market lost
  money. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"broker": "paper"`, `"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except trader-broker, and only when trader-risk passed that
  exact order today and the user typed an explicit yes for that one order in the chat; live, also
  Allow once on Claude's card because the order tool is set to "Needs approval". Never "Always allow".
- No F&O, MIS leverage (margin) or short selling unless the config allows it and the user confirms.
- A simulation from the stock's own recent bars is not a prediction. Same seed, same numbers.
