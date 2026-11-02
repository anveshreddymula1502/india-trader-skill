---
name: trader-risk
description: >-
  Risk Manager for NSE / BSE intraday orders. Checks every proposed order
  against your limits and stops anything over them, before it can reach the
  broker. For an entry: a stop is required, the loss at the stop with the
  round trip's charges must fit max_loss_per_trade_inr, reward:risk must
  meet the minimum, today's losses at risk must fit max_daily_loss_inr,
  trades a day are capped, and the clock must be inside the entry window
  (9:30 to 14:30 IST, never on an NSE holiday). For every order: whole
  shares, NSE or BSE, MIS or CNC, prices on the NSE tick for their band, no
  F&O, no shorts, no margin unless allowed. PASS or BLOCK with the reasons,
  recorded by fingerprint so trader-broker only shows the exact order that
  passed. Use when the user says "check this trade", "is this within my
  limits", "risk check", "can I take this", or after /trader-budget and
  before /trader-broker.
argument-hint: "[--orders FILE]"
---

# trader-risk

The Risk Manager is the rule book that does not get tired or excited. It
reads the proposed orders and gives each one PASS or BLOCK, with the reason
in plain words. A BLOCK is final for that order; the fix is a different
order or different rules, never an override.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows, run the commands with `python` instead of `python3`: the Windows Python installer
does not create a `python3` command, and `python3` there opens the Microsoft Store instead.

```bash
python3 "${CLAUDE_SKILL_DIR}/check.py"                        # trader/ files, writes trader/state/risk.json
python3 "${CLAUDE_SKILL_DIR}/check.py" --now "2026-11-02 09:36"
python3 "${CLAUDE_SKILL_DIR}/check.py" --json
python3 "${CLAUDE_SKILL_DIR}/check.py" --no-write
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/orders.json` | the proposed orders (trader-budget, or `ticket.py flatten`) |
| `trader/config.json` | your limits (see `trader-budget/config.example.json`) |
| `trader/portfolio.json` | cash and positions; without it, a fresh account funded with the budget |
| `trader/prices.json` | fresh prices (trader-alerts); a stale price is not used to size the risk |
| `trader/state/broker.json` | what was placed today: trades, losses at risk, duplicates |
| `trader/state/risk.json` | the verdicts, by fingerprint, for trader-broker |

## What blocks

Every order: format (whole-share qty, no rupee amounts, known type, NSE or
BSE, MIS or CNC, a bracket with both legs, every price on the tick for its
band), asset (F&O symbols ending in FUT, CE or PE are off unless
`"allow_options": true`), short (selling more than you hold, unless
`"allow_short": true`).

An entry, on top: blocked list, min and max order size, position cap, cash
buffer and margin (the broker's MIS leverage counts as margin), duplicates
(the same symbol and side twice today), max orders a day, a stop (required),
max loss with charges, reward:risk, daily loss, max trades a day, and the
entry window (9:30 to 14:30 IST on a trading day).

An exit (a sell of shares you hold) is only checked for format, asset and
shorts: getting out must always be possible.

There is no pattern-day-trader rule in India, and SEBI's framework for
retail algo orders through broker APIs is aimed at automated order flow,
not orders a person approves one at a time.

## Example: the worked example

```
PASS  #1 buy RELIANCE 60 shares, entry
          entry 1234.50 (the plan's entry), stop 1223.10, target 1245.90: risk 11.40 a share
          max loss ₹757.11 with charges (limit ₹1,000), reward:risk 1.00 (min 1)
          today before this: 0 of 3 trades, ₹0 of ₹3,000 daily loss
```

At 14:31 the same order is blocked: "window: no new entries after 14:30 IST".
With the stop at 1223.15 it is blocked: "not on the ₹0.10 tick for its price band".

## Steps

1. Run `check.py`. Show each verdict with its reasons and warnings.
2. BLOCK: explain the reason in one line and stop. Do not suggest raising a
   limit to make an order pass; the user can change their own rules.
3. PASS: hand off to `/trader-broker`. It still asks the user yes or no.

## What it never does

It never places an order, never edits the orders or the config, and never
passes an order it did not check today.

## Safety

- Education and tooling, not financial advice, and not a SEBI-registered adviser or research analyst.
  SEBI's own study of FY23 found about 7 in 10 individual intraday traders in the cash market lost
  money. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"broker": "paper"`, `"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except trader-broker, and only when trader-risk passed that
  exact order today and the user typed an explicit yes for that one order in the chat; live, also
  Allow once on Claude's card because the order tool is set to "Needs approval". Never "Always allow".
- No F&O, MIS leverage (margin) or short selling unless the config allows it and the user confirms.
- Price bands (circuits) and the ASM / GSM surveillance lists are not checked yet: look at them on
  your broker's app before you say yes.
