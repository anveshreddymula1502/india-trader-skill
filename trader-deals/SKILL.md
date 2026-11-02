---
name: trader-deals
description: >-
  Big-money tracker for the NSE (the India pack's answer to the Pelosi
  tracker). Reads the day's bulk deals (one client trading more than 0.5 %
  of a company's shares in a day) and block deals (single trades of ₹25 crore
  or more in the block windows) from the NSE's public files, ranks them by
  value in ₹ crore, keeps a year of history so you can search by symbol or by
  client (a fund, a promoter, a broker), and lists insider-trading (SEBI PIT
  Regulation 7) and takeover or pledge (SAST Regulations 29 and 31)
  disclosures from the NSE announcements. Flags deals in your watchlist,
  plan or portfolio. Public disclosures published after the trades: never
  inside information. Use when the user says "who's buying", "bulk deals",
  "block deals", "did a fund buy RELIANCE", "what did HDFC Mutual Fund buy",
  "promoter selling", "insider trades", "pledge", or on an evening schedule.
argument-hint: "[today|new|watch|symbol SYM|client NAME|disclosures]"
---

# trader-deals

The big-money tracker shows who bought or sold a lot of a stock, from the
NSE's own records. It is the Indian stand-in for the US pack's Congress
tracker: public disclosures of large or insider trades, read as soon as they
are published. It tells you who and how much, never why.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows, run the commands with `python` instead of `python3`: the Windows Python installer
does not create a `python3` command, and `python3` there opens the Microsoft Store instead.

```bash
python3 "${CLAUDE_SKILL_DIR}/deals.py" today                 # today's bulk and block deals, biggest first
python3 "${CLAUDE_SKILL_DIR}/deals.py" new                   # only what is new since the last run
python3 "${CLAUDE_SKILL_DIR}/deals.py" watch                 # deals and disclosures in your symbols
python3 "${CLAUDE_SKILL_DIR}/deals.py" symbol RELIANCE
python3 "${CLAUDE_SKILL_DIR}/deals.py" client "hdfc mutual"
python3 "${CLAUDE_SKILL_DIR}/deals.py" disclosures --days 7
```

Other flags: `--show N`, `--days N`, `--json`, `--offline DIR`, `--now` (IST).

## What the records are

| record | what | when |
| --- | --- | --- |
| bulk deal | one client's trades in a stock that add up to more than 0.5 % of its listed shares in a day, in the normal market | published after the close |
| block deal | a single trade of at least ₹25 crore (since December 2025) in the 8:45 to 9:00 AM window or the short afternoon window, near the reference price | published the same day |
| insider (PIT Reg 7) | promoters, directors and designated employees reporting their own trades | within days, via the company |
| takeover / pledge (SAST Reg 29, 31) | crossing 5 % and each 2 % after; promoters pledging shares | within days, via the company |

The bulk and block files hold one day. History builds up from the first
day you run the tool (`trader/state/deals.json`, 365 days), so schedule
`deals.py new` for each evening around 19:00 IST.

## Steps

1. `deals.py today` (or `new` on a schedule). Lead with the biggest deals
   and any marked `*` (in the user's watchlist, plan or portfolio).
2. For a stock: `deals.py symbol SYM` shows kept deals and recent insider or
   takeover filings. For a fund or person: `deals.py client NAME`.
3. Say plainly what a deal does not tell you: a buyer and a seller on the
   same day can be a broker making markets (the same client both sides), a
   fund can sell to meet redemptions, a block deal is often a pre-arranged
   transfer between two institutions.

## Example: Monday 2026-11-02

```
NSE deals for 2026-11-02: 87 bulk (₹1,234.97 cr), 0 block (₹0.00 cr).
  2026-11-02 bulk  EDELALTS     BUY       806,167 @   1,679.75 = ₹   135.42 cr  HDFC MUTUAL FUND
  2026-11-02 bulk  EDELALTS     BUY       700,000 @   1,691.80 = ₹   118.43 cr  CARNELIAN ASSET MANAGEMENT ...
  2026-11-02 bulk  RATNAVEER    SELL    1,600,595 @     376.41 = ₹    60.25 cr  ARIHANT CAPITAL MARKETS LIMITED
  2026-11-02 bulk  RATNAVEER    BUY     1,569,808 @     377.20 = ₹    59.21 cr  ARIHANT CAPITAL MARKETS LIMITED
```

The last two lines are one broker on both sides of the same stock: that is
trading volume, not a bet.

## What it never does

It never says a deal is a reason to buy or sell, never guesses why a client
traded, and never treats a public disclosure as inside information.

## Safety

- Education and tooling, not financial advice, and not a SEBI-registered adviser or research analyst.
  SEBI's own study of FY23 found about 7 in 10 individual intraday traders in the cash market lost
  money. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"broker": "paper"`, `"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except trader-broker, and only when trader-risk passed that
  exact order today and the user typed an explicit yes for that one order in the chat; live, also
  Allow once on Claude's card because the order tool is set to "Needs approval". Never "Always allow".
- No F&O, MIS leverage (margin) or short selling unless the config allows it and the user confirms.
- Following big money is not a strategy: a deal is disclosed after it is done, at its price, not yours.
