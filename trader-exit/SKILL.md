---
name: trader-exit
description: >-
  Exit Planner for NSE intraday trades. Sets your stop and your target before
  you enter, so you know when to get out. Reads the entry from trader-entry
  (or a price you give), puts the stop at the opening-range midpoint by
  default (or the range low, a price, a percent, or K x ATR) and the target
  at 2R by default (1R, 1.5R, or a price), rounds both to the NSE tick size
  for the price band (₹0.01 under ₹250, ₹0.05 to ₹1,000, ₹0.10 to ₹5,000 and
  so on) so the exchange will accept them, and sets the flat-by time (15:10
  IST, before the broker's MIS square-off). Refuses a stop on the wrong side,
  a stop too tight to survive the spread, or an entry that has not
  triggered. Writes trader/plan.json. Long side only, never places an order.
  Use when the user says "where's my stop", "set my stop", "set a target",
  "plan my exit", "how much am I risking a share", "1R / 2R", or after
  /trader-entry triggers and before /trader-timemachine and /trader-budget.
argument-hint: "[--stop or-mid|or-low|price:X|pct:X|atr:K] [--target 2R|price:X]"
---

# trader-exit

The Exit Planner decides how a trade ends before it begins: where it is
wrong (the stop), where it is good enough (the target), and the time it ends
either way (flat by 15:10). Deciding after the entry is how a small loss
becomes a large one. It writes the plan down and stops; it buys nothing.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows, run the commands with `python` instead of `python3`: the Windows Python installer
does not create a `python3` command, and `python3` there opens the Microsoft Store instead.

```bash
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan                                   # from trader/entry.json: or-mid stop, 2R target
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --stop or-mid --target 1R --write # the worked example
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --symbol RELIANCE --entry 1234.50 --or-high 1231.60 --or-low 1214.60
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --stop atr:1.5 --offline RELIANCE.json
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --symbol TCS --entry 2540 --setup level --stop pct:1
python3 "${CLAUDE_SKILL_DIR}/exit.py" show                                   # the current trader/plan.json
```

Other flags: `--flat-by HH:MM`, `--date`, `--time "9:35 AM"`, `--json`,
`--now "2026-11-02 09:36"` (IST).

## What it reads and writes

| file | what |
| --- | --- |
| `trader/entry.json` | the trigger from trader-entry: symbol, price, time, bar, opening range |
| `trader/config.json` | `flat_by` (15:10), `min_reward_risk` (1.0, only a warning here), `tick_size` (optional override) |
| `trader/plan.json` | with `--write`: entry, stop, target, risk a share, reward:risk, tick, flat_by |

## The rules

- **Stops** round DOWN to the tick (away from the entry): `or-mid` (the
  default for an orb), `or-low`, `price:X`, `pct:X`, `atr:K` (K times the
  14-bar ATR on the session's bars to the entry).
- **Targets** round half up to the tick: `2R` (default), `1R`, `1.5R`, or `price:X`.
- **Tick sizes** (NSE cash market since April 15, 2025), by price band:
  under ₹250: 0.01; to ₹1,000: 0.05; to ₹5,000: 0.10; to ₹10,000: 0.50; to
  ₹20,000: 1.00; above: 5.00. NSE sets a stock's band once a month from its
  price, so near a band edge set `"tick_size"` if the broker rejects a price.
- **Refused:** a stop at or above the entry, a target at or below it, a risk
  under 0.05% of the price, an entry.json that has not triggered (unless
  `--entry` plans ahead), a short.
- **Flat by 15:10.** Brokers square off intraday (MIS) positions on their own
  from about 15:15 to 15:25, at market, and many charge for it. A flat-by
  after 15:15 gets a warning; one at or after 15:30 is refused.

## Steps

1. After `/trader-entry` triggers (or with the user's own entry), run
   `exit.py plan`, with the user's choice of stop and target if they have one.
2. Show the plan: entry, stop (and why), target, risk a share and as a
   percent, reward:risk, flat-by. Ask if they want a different stop or target.
3. `--write` when it is settled. Then `/trader-timemachine` and `/trader-budget`.

## Example: the worked example

```
Exit plan: RELIANCE long, Mon 2026-11-02, opening-range breakout on 5-minute bars
  Entry         ₹1,234.50 at 9:35 AM (bar 3)
  Stop          ₹1,223.10  opening-range midpoint: (₹1,231.60 + ₹1,214.60) / 2 = ₹1223.1
  Target        ₹1,245.90  1R (one times the risk)
  Risk a share  ₹11.40 (0.92% of the entry)
  Reward:risk   1.0
  Flat by       15:10 IST, win or lose: an intraday (MIS) trade, no overnight hold
```

## What it never does

It never places an order, never sizes the position (that is `/trader-budget`),
never moves a stop further away once set, and never plans a short.

## Safety

- Education and tooling, not financial advice, and not a SEBI-registered adviser or research analyst.
  SEBI's own study of FY23 found about 7 in 10 individual intraday traders in the cash market lost
  money. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"broker": "paper"`, `"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except trader-broker, and only when trader-risk passed that
  exact order today and the user typed an explicit yes for that one order in the chat; live, also
  Allow once on Claude's card because the order tool is set to "Needs approval". Never "Always allow".
- No F&O, MIS leverage (margin) or short selling unless the config allows it and the user confirms.
- A stop is a plan, not a guarantee: a gap, a circuit or a fast market can fill past it.
