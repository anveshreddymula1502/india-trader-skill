---
name: trader-budget
description: >-
  Budget Manager for NSE intraday trades. Sizes every position to your
  budget and your max loss per trade, in rupees, with the round trip's
  charges inside the max loss (brokerage, STT, exchange charges, SEBI fee,
  stamp duty and GST, on a discount broker's intraday schedule you can
  override). Reads the trade plan from trader-exit (entry, stop, target),
  finds the whole shares that fit four limits (max loss per trade, position
  cap, max order, cash after a buffer; no MIS leverage), refuses a trade
  whose stop is too far for your max loss or whose target does not cover the
  fees, and writes one bracket order (entry, SL-M stop-loss, LIMIT target)
  to trader/orders.json for trader-risk. Never places anything. Use when the
  user says "how many shares", "size this trade", "how much should I buy",
  "what's my position size", "risk 1000 rupees", or after /trader-exit or
  /trader-timemachine and before /trader-risk.
argument-hint: "[--budget RUPEES] [--limit [PRICE]]"
---

# trader-budget

The Budget Manager turns a plan into a number of shares. The number comes
from the stop, not from how good the trade looks: the further away the stop,
the fewer shares, so the loss at the stop stays the same. In India the
charges matter too: on a ₹75,000 intraday round trip they are about ₹73, a
tenth of a ₹750 loss. So they go inside the max loss, not on top of it.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows, run the commands with `python` instead of `python3`: the Windows Python installer
does not create a `python3` command, and `python3` there opens the Microsoft Store instead.

```bash
python3 "${CLAUDE_SKILL_DIR}/size.py"                     # trader/plan.json + trader/config.json
python3 "${CLAUDE_SKILL_DIR}/size.py" --write             # write trader/orders.json
python3 "${CLAUDE_SKILL_DIR}/size.py" --limit             # a limit order at the plan's entry
python3 "${CLAUDE_SKILL_DIR}/size.py" --budget 200000 --json
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/plan.json` | entry, stop, target, flat_by (from trader-exit) |
| `trader/config.json` | budget, cash_buffer_pct, max_position_pct, max_order_inr, min_order_inr, max_loss_per_trade_inr, min_reward_risk, charges, exchange, product |
| `trader/prices.json` | a fresh price (under 15 minutes) above the plan's entry sizes at that price |
| `trader/portfolio.json` | its cash caps the size, if it exists |
| `trader/orders.json` | with `--write`: one proposed bracket order |

Start the config from `config.example.json` in this folder: a ₹1,00,000
budget, ₹1,000 max loss a trade, ₹3,000 a day, 3 trades a day, NSE, MIS,
paper.

## The rule

shares = the biggest whole number that fits all of:

- **max loss:** shares x (entry - stop) + the charges of buying at the entry
  and selling at the stop <= `max_loss_per_trade_inr`
- **position cap:** shares x entry <= budget x `max_position_pct`
- **max order:** shares x entry <= `max_order_inr`
- **cash:** shares x entry <= budget minus the cash buffer (or the cash in
  the portfolio). MIS leverage is not used: cash means cash.

No order when: zero shares fit, reward:risk is under `min_reward_risk`, the
order is under `min_order_inr`, or the target would not even cover the
charges.

## Charges (an estimate; the contract note is the real number)

| item | default |
| --- | --- |
| brokerage | min(0.03 % of each leg, ₹20) per executed order |
| STT | 0.025 % of the sell side |
| exchange transaction charge | 0.00297 % of both sides (NSE) |
| SEBI fee | ₹10 a crore of both sides |
| stamp duty | 0.003 % of the buy side |
| GST | 18 % of brokerage + exchange charge + SEBI fee |

Change any rate under `"charges"` in the config, or set `"charges": false`.

## Example: the worked example

```
Limits (whole shares; the smallest one wins):
  max loss      ₹1,000 max loss / 11.40 risk a share, with charges              80 shares
  position cap  75% of ₹1,00,000 = ₹75,000 / 1234.50                            60 shares  <- binds
  max order     ₹75,000 / 1234.50                                               60 shares
  cash          budget ₹1,00,000 minus the ₹10,000 buffer = ₹90,000 / 1234.50    72 shares

Size: 60 shares of RELIANCE = ₹74,070 at 1234.50.
Max loss at the stop: 60 x 11.40 = ₹684, plus ₹73.11 charges = ₹757.11.
At the target: ₹610.50 after ₹73.50 charges.
```

## Steps

1. Run `size.py`. Show the limits table and which one binds, the size, the
   max loss at the stop with charges, and the net at the target.
2. If it refuses, say why in its words and stop. Do not shrink the stop to
   make a trade fit: that is a different plan, back at `/trader-exit`.
3. `--write`, then `/trader-risk`.

## What it never does

It never places an order, never uses MIS leverage, never sizes a short or
F&O, and never rounds a share count up.

## Safety

- Education and tooling, not financial advice, and not a SEBI-registered adviser or research analyst.
  SEBI's own study of FY23 found about 7 in 10 individual intraday traders in the cash market lost
  money. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"broker": "paper"`, `"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except trader-broker, and only when trader-risk passed that
  exact order today and the user typed an explicit yes for that one order in the chat; live, also
  Allow once on Claude's card because the order tool is set to "Needs approval". Never "Always allow".
- No F&O, MIS leverage (margin) or short selling unless the config allows it and the user confirms.
- Intraday equity profits are taxed as speculative business income in India. Nothing here is tax advice.
