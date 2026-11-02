---
name: trader-alerts
description: >-
  Price Alerts for NSE stocks. Rings when a price, a stop, a target or the
  clock hits. Turns the trade plan into three alerts in one go (the stop, the
  target and the 15:10 flat-by, before the broker's MIS square-off), plus
  above / below / percent-move alerts and the 9:15 opening bell. Knows the
  NSE session and its 2026 holidays (clock). Reads free, delayed Yahoo quotes
  (RELIANCE.NS) and writes trader/prices.json for trader-budget and
  trader-risk. Each alert rings once. Use when the user says "alert me",
  "tell me if it hits my stop", "watch my position", "is the market open",
  "remind me to close by 3:10", "price of RELIANCE", or after /trader-broker
  places a trade.
argument-hint: "[add|check|clock|quote] [SYMBOL]"
---

# trader-alerts

Alerts ring; they do not trade. The stop-loss order at the broker (or the
paper broker's leg) is what actually gets you out. The alerts tell you it
happened, and remind you to be flat before the broker squares you off.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows, run the commands with `python` instead of `python3`: the Windows Python installer
does not create a `python3` command, and `python3` there opens the Microsoft Store instead.

```bash
python3 "${CLAUDE_SKILL_DIR}/alerts.py" clock                          # is the NSE open? next open
python3 "${CLAUDE_SKILL_DIR}/alerts.py" quote RELIANCE TCS --write     # quotes -> trader/prices.json
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --from-plan                # stop, target, flat-by from trader/plan.json
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --symbol INFY --pct 3
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --opening-bell
python3 "${CLAUDE_SKILL_DIR}/alerts.py" check                          # rings what hit, once
python3 "${CLAUDE_SKILL_DIR}/alerts.py" list
python3 "${CLAUDE_SKILL_DIR}/alerts.py" reset reliance-plan-stop
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/alerts.json` | the rules (see `alerts.example.json`) |
| `trader/state/alerts.json` | which rules rang, and when |
| `trader/prices.json` | the quotes each check reads, for trader-budget and trader-risk |
| `trader/plan.json` | for `add --from-plan` |

## The clock

NSE equity: pre-open call auction 9:00 to 9:08, normal market 9:15 to 15:30
IST, weekdays, except the 2026 trading holidays from NSE's circular (Republic
Day, Holi, Ram Navami, Mahavir Jayanti, Good Friday, Ambedkar Jayanti,
Maharashtra Day, Bakri Id, Muharram, Ganesh Chaturthi, Gandhi Jayanti,
Dussehra, Diwali Balipratipada, Guru Nanak Jayanti, Christmas). No early
closes. Muhurat trading (one evening hour on Diwali, Sunday 2026-11-08) is
not in the calendar. After 2026 the clock says the list is unknown.

## Steps

1. After a trade is placed, `alerts.py add --from-plan`.
2. Run `alerts.py check` every few minutes while it is open: a `/loop 5m`,
   or a scheduled task. Read each ALERT to the user.
3. When the flat-by rings and the position is open: `ticket.py flatten`,
   `/trader-risk`, and the user's yes (paper: `paper.py sync` closes it).

## Example: the worked example

```
ALERT Flat by: it is 15:10 IST (set for 15:10), the market closes at 15:30. If RELIANCE is still open,
close it before the broker's MIS square-off: trader-broker flatten --symbol RELIANCE builds the sell
ticket, then trader-risk and your yes.
```

## What it never does

It never places, changes or cancels an order. Free Yahoo quotes are delayed
and unofficial: for alerts and sizing checks, never for timing an order.

## Safety

- Education and tooling, not financial advice, and not a SEBI-registered adviser or research analyst.
  SEBI's own study of FY23 found about 7 in 10 individual intraday traders in the cash market lost
  money. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"broker": "paper"`, `"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except trader-broker, and only when trader-risk passed that
  exact order today and the user typed an explicit yes for that one order in the chat; live, also
  Allow once on Claude's card because the order tool is set to "Needs approval". Never "Always allow".
- No F&O, MIS leverage (margin) or short selling unless the config allows it and the user confirms.
- An alert is information, not an order.
