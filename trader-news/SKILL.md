---
name: trader-news
description: >-
  News Monitor for NSE stocks. Tracks the exchange filings and the headlines
  on every stock you watch or hold and flags what moves it: NSE corporate
  announcements (results, board meetings, dividends, bonus and splits,
  management changes, deals, fund raising, insider and takeover disclosures,
  the exchange asking about a rumour), Google News India headlines, and how
  far each stock has moved today. Warns RESULTS DUE when a company's board
  meets on results today or on the next trading day. Prints only what is new
  since the last check, in IST, and keeps a 90-day archive of announcements
  for trader-analyst and trader-deals. Use when the user says "any news on
  RELIANCE", "what's happening with my stocks", "why is it moving", "check
  the filings", "results date", "news before I trade", or after
  /trader-scanner and before /trader-entry.
argument-hint: "[SYMBOL ...] [--hours N] [--all]"
---

# trader-news

The News Monitor reads what the companies told the exchange and what the
papers wrote, for your stocks only, and shows what is new. For a day trader
the most useful line is the first one: RESULTS DUE. A company that reports
today or tomorrow can gap past any stop.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows, run the commands with `python` instead of `python3`: the Windows Python installer
does not create a `python3` command, and `python3` there opens the Microsoft Store instead.

```bash
python3 "${CLAUDE_SKILL_DIR}/news.py"                               # watchlist + plan + portfolio
python3 "${CLAUDE_SKILL_DIR}/news.py" --symbols RELIANCE TCS INFY
python3 "${CLAUDE_SKILL_DIR}/news.py" --symbols MARICO --all --hours 72
python3 "${CLAUDE_SKILL_DIR}/news.py" --no-headlines                # exchange filings only
python3 "${CLAUDE_SKILL_DIR}/news.py" --market                      # filings for every NSE stock
```

`--market` adds every company on NSE's equity list to the filings and the
RESULTS DUE check (the NSE feed is one request for the whole market anyway);
headlines and moves stay on your own symbols. The evening routine
(`schedules/evening.md`) uses it.

Other flags: `--no-moves`, `--move-pct 3`, `--json`, `--dry-run`,
`--offline DIR`, `--now "2026-11-02 18:00"` (IST).

## What it reads and writes

| file | what |
| --- | --- |
| NSE announcements RSS | every company's filings for about the last day: subject, text, link to the PDF or XBRL |
| NSE `EQUITY_L.csv` | company names to symbols; cached a day in `trader/state/equity_l.csv` |
| Google News RSS (India) | headlines naming the company, last two days |
| Yahoo chart API | today's move against yesterday's close |
| `trader/state/news.json` | what you have already seen (30 days) |
| `trader/state/announcements.json` | every announcement read, 90 days, for trader-analyst and trader-deals |

## Reading the output

- `RESULTS DUE TODAY` / `RESULTS DUE <date>`: a board meeting on financial
  results today or on the next trading day. Say it first. An intraday trade
  in that stock is a bet on the results as much as on the chart.
- `MOVING`: 3 % or more from yesterday's close.
- `!` marks filings that tend to move a stock: results, deals, takeover or
  pledge, legal, bonus or split, and a rumour check.
- Each line has its tags and the link. Filings are the company's own words;
  headlines are leads, not facts.

## Steps

1. Run `news.py` (or `--symbols` for the user's stocks).
2. Lead with any RESULTS DUE line and any MOVING line, then the new filings,
   then the headlines that matter. Skip the noise (NAV declarations, newspaper
   ads, routine compliance).
3. If a filing matters, open the link and read it before summarising it.
4. For a results filing: `/trader-analyst SYMBOL` lays out the numbers.
5. Run it daily (a scheduled task) so the announcement archive stays whole:
   the NSE feed itself only holds about a day.

## Example: Monday 2026-11-02, after the close

```
RELIANCE   ₹1,300.00 +11.60% vs yesterday's close ₹1,164.90 at 15:29 IST  MOVING
! 2026-11-02 21:04 IST  BOSCHLTD   NSE filing      Board Meeting Intimation: ... to consider and approve Stock split/Bonus.
  2026-11-02 18:47 IST  MARICO     BusinessLine    Marico Q2 profit rises 31% to ₹550 crore as foods, digital-first, ...
! 2026-11-02 15:40 IST  MARICO     NSE filing      Outcome of Board Meeting: Please find enclosed outcome of the Board Meeting ...
```

## What it never does

It never places an order, never calls news good or bad for a price, and
never treats a headline as confirmed. It does not scrape sites that block
scripts: what it reads, a browser reads too, without logging in.

## Safety

- Education and tooling, not financial advice, and not a SEBI-registered adviser or research analyst.
  SEBI's own study of FY23 found about 7 in 10 individual intraday traders in the cash market lost
  money. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"broker": "paper"`, `"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except trader-broker, and only when trader-risk passed that
  exact order today and the user typed an explicit yes for that one order in the chat; live, also
  Allow once on Claude's card because the order tool is set to "Needs approval". Never "Always allow".
- No F&O, MIS leverage (margin) or short selling unless the config allows it and the user confirms.
- Google News and Yahoo are free and unofficial; the NSE filing is the primary source.
