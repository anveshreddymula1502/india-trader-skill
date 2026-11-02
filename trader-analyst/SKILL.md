---
name: trader-analyst
description: >-
  Earnings Analyst for NSE companies. Lays out a company's reported numbers
  quarter by quarter in rupees crore (revenue, gross, operating and net
  margins, net profit, diluted EPS, growth against the same quarter a year
  earlier, the last four quarters and the last two years), labelled in
  India's April to March fiscal year (Q2 FY27), from Yahoo Finance's
  fundamentals. Then finds the company's newest results filing on the NSE
  (outcome of the board meeting, results press release, integrated
  financial filing), saves the PDF, and says when it is newer than the
  numbers, so Claude reads the filing and sums up what changed. Also gives
  the next results date. Numbers only, never a buy or sell call. Use when the
  user says "how were the results", "earnings for MARICO", "what changed this
  quarter", "Q2 numbers", "is profit growing", "when are results", or after
  /trader-news shows a results filing.
argument-hint: "[SYMBOL ...] [--quarters N]"
---

# trader-analyst

The Earnings Analyst answers "what did the company just report, and what
changed?" with the company's own numbers. The table comes from Yahoo, which
is quick but lags: the newest quarter often appears days after the results.
So it also finds the filing on the NSE, and when the filing is newer than
the table, Claude reads the filing.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows, run the commands with `python` instead of `python3`: the Windows Python installer
does not create a `python3` command, and `python3` there opens the Microsoft Store instead.

```bash
python3 "${CLAUDE_SKILL_DIR}/facts.py" MARICO
python3 "${CLAUDE_SKILL_DIR}/facts.py" RELIANCE TCS --quarters 8
python3 "${CLAUDE_SKILL_DIR}/facts.py" MARICO --metrics trader/metrics.json
python3 "${CLAUDE_SKILL_DIR}/facts.py" MARICO --no-download --json
```

## What it reads and writes

| file | what |
| --- | --- |
| Yahoo fundamentals time series | quarterly and annual revenue, gross profit, operating income, net profit, diluted EPS (INR) |
| NSE announcements RSS + `trader/state/announcements.json` | the results filings (the archive is kept by trader-news) |
| `trader/filings/` | the saved filing PDF, `<SYMBOL>-<file>.pdf` |
| `trader/metrics.json` | with `--metrics`: one row per symbol |

## Steps

1. Run `facts.py SYMBOL`.
2. Show the table and the "What changed" lines in plain words: growth
   against a year earlier first (many businesses are seasonal), then margins.
3. If it prints `NOTE: Yahoo does not have the ... quarter yet`, read the
   saved filing PDF with the Read tool. Quote the filing's own numbers for
   the new quarter: revenue from operations, EBITDA if given, net profit,
   EPS, and the same quarter last year. Say whether they are consolidated or
   standalone (Indian results carry both; prefer consolidated and say so).
   Never mix Yahoo's figures with the filing's in one comparison.
   Reading a PDF needs poppler (`pdftoppm`) on the machine: Windows
   `winget install oschwartz10612.Poppler`, macOS `brew install poppler`,
   Linux `apt-get install poppler-utils`. Without it, give the user the link.
4. Mention the next results date if there is one.
5. No filing found? The NSE feed holds about a day: say so, and suggest
   running `/trader-news` daily so the archive catches the next one.

## Example: MARICO, Monday 2026-11-02 evening

```
quarter end fiscal      revenue  rev yoy   gross    oper     net   net prof  EPS dil EPS yoy
2026-06-30  Q1 FY27       3,957   +22.9%   46.6%   19.3%   15.9%        630     4.85  +24.7%
...
Latest results filing on the NSE, 2026-11-02 15:40 IST: Outcome of Board Meeting
NOTE: Yahoo does not have the Q2 FY27 quarter (ending 2026-09-30) yet: the numbers above stop at
2026-06-30. Read the filing: trader/filings/MARICO-marico_02112026153942_Outcome.pdf
```

## Rules

- ₹1 crore = ₹10 million. Quarters are fiscal: Q1 is April to June.
- A quarter missing in Yahoo's data is shown as missing, never estimated.
- Net profit above operating profit means other income or one-offs: say so.
- One quarter is one data point; results do not predict the next day's price.

## What it never does

It never says a stock is a buy or a sell, never forecasts, never places an
order, and never presents Yahoo's lagging figures as the latest quarter.

## Safety

- Education and tooling, not financial advice, and not a SEBI-registered adviser or research analyst.
  SEBI's own study of FY23 found about 7 in 10 individual intraday traders in the cash market lost
  money. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"broker": "paper"`, `"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except trader-broker, and only when trader-risk passed that
  exact order today and the user typed an explicit yes for that one order in the chat; live, also
  Allow once on Claude's card because the order tool is set to "Needs approval". Never "Always allow".
- No F&O, MIS leverage (margin) or short selling unless the config allows it and the user confirms.
- Yahoo's fundamentals are free and unofficial; the company's filing is the primary source.
