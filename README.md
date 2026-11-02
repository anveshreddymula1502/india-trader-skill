# The India Trader skill

11 Claude skills for intraday trading on the NSE: scan the Nifty for setups, track the filings and the news, time every entry and exit, and replay every outcome before you risk a rupee. Paper trading first.

Free, MIT, no signup, no API key. The tools are plain Python that read free
public data: Yahoo Finance charts and fundamentals (`RELIANCE.NS`), the NSE's
equity list, corporate announcements and bulk / block deal files, the Nifty
index lists from niftyindices.com, and Google News (India).

This is the India port of the
[Day Trader skill](https://github.com/Jakeschincariol/day-trader-skill): IST and
the NSE session, the NSE's 2026 holidays, rupees with Indian digit grouping,
NSE tick sizes, Indian intraday charges inside every max loss, an MIS flat-by
before the broker's square-off, a built-in paper broker, and Zerodha Kite for
when you go live. The news monitor reads NSE filings instead of SEC 8-Ks, the
earnings analyst reads Yahoo's numbers and the NSE results filing instead of
SEC XBRL, and the Pelosi tracker becomes a big-money tracker: bulk, block and
insider deals.

No trade goes through until you say yes. Nothing in this pack can place an
order on its own. Paper trading is the default, and it is a real simulator,
not a setting: Indian brokers have no paper accounts.

**New here? Read [GUIDE.md](GUIDE.md):** setup, your config, the trading day
hour by hour, and a full worked trade with the real output of every command.

## Install

As a plugin, in Claude Code, straight from GitHub:

```
/plugin marketplace add anveshreddymula1502/india-trader-skill
/plugin install india-trader-skill@india-trader-skill
```

Or from a local copy (`git clone https://github.com/anveshreddymula1502/india-trader-skill.git`):

```
/plugin marketplace add ./india-trader-skill
/plugin install india-trader-skill@india-trader-skill
```

Plugin skills are namespaced: `/india-trader-skill:trader-scanner` and so on.
Copy the folders instead if you want plain `/trader-scanner`:

```bash
cp -r india-trader-skill/trader-* ~/.claude/skills/
```

The tools need Python 3.8 or newer. Nothing to pip install. The commands here
say `python3` (macOS and Linux); on Windows use `python` instead, because the
Windows installer does not create a `python3` command and `python3` there
opens the Microsoft Store. For Claude to
read the results PDFs that `/trader-analyst` saves, install poppler
(`pdftoppm`). Start your config from the example:

```bash
mkdir -p trader && cp trader-budget/config.example.json trader/config.json
```

## The eleven

| command | job | what it does |
| --- | --- | --- |
| `/trader-scanner` | Chart Scanner | Scans the Nifty 500 (or every NSE EQ stock) for opening-range breakouts, flags, oversold bounces. |
| `/trader-news` | News Monitor | Tracks NSE filings and headlines on your stocks, and warns when results are due. |
| `/trader-entry` | Entry Timer | Watches a setup bar by bar and tells you the moment to get in. |
| `/trader-exit` | Exit Planner | Sets your stop and target on the NSE tick, and a 15:10 flat-by, before you enter. |
| `/trader-timemachine` | Time Machine | Replays 10,000 sessions of the trade, plus every past time the setup fired. |
| `/trader-budget` | Budget Manager | Sizes every position to your budget and max loss in rupees, charges included. |
| `/trader-risk` | Risk Manager | Checks every order against your limits, the entry window and the tick, and blocks what fails. |
| `/trader-broker` | Order Executor | Paper trades by default; Zerodha Kite when you go live; never without your yes. |
| `/trader-alerts` | Price Alerts | Rings on the stop, the target, the flat-by and the opening bell. |
| `/trader-analyst` | Earnings Analyst | Lays out the quarterly numbers in ₹ crore and finds the latest results filing to read. |
| `/trader-deals` | Big-Money Tracker | Bulk and block deals, and insider and takeover disclosures, by stock or by client. |

## How to use it

Everything lands in a `trader/` folder in your project, and each skill reads
what the last one wrote:

```
scanner -> news -> entry -> exit -> timemachine -> budget -> risk -> broker   (one trade)
alerts: stop, target, flat by 15:10                                            (while it is open)
news / analyst / deals                                                         (on a schedule)
```

The worked example: RELIANCE, Monday November 2 2026, real data (the tests
replay it from saved bars).

1. **`/trader-scanner`** at 9:45 AM IST: of the Nifty 50, 14 charts had closed
   above their 15-minute opening range. RELIANCE is one: range 1,214.60 to
   1,231.60, the 9:30 bar closed at 1,234.50, 0.24 % over the top.
2. **`/trader-entry`**: triggered at 9:35 AM, the first 5-minute close above
   the range, 1,234.50.
3. **`/trader-exit`**: stop at the range midpoint, 1,223.10 (on the ₹0.10
   tick), so ₹11.40 a share at risk; target one times that, 1,245.90; flat
   by 15:10.
4. **`/trader-timemachine`**: 10,000 replays drawn from RELIANCE's own bars
   over the 58 sessions before (seed 19): target first 26.4 %, stop first
   32.9 %, neither 40.7 %. The same rule on those 58 real sessions fired 28
   times: 13 target, 11 stop, 4 neither. Verdict: leans toward the stop.
5. **`/trader-budget`** with a ₹1,00,000 account and a ₹1,000 max loss: the
   75 % position cap binds at 60 shares (₹74,070). Loss at the stop: 60 x
   11.40 = ₹684, plus ₹73.11 of charges = ₹757.11. It writes one bracket
   order: buy 60 RELIANCE, NSE, MIS, then an SL-M sell at 1,223.10 and a
   LIMIT sell at 1,245.90.
6. **`/trader-risk`**: PASS, with the reasons it checked.
7. **`/trader-broker`** shows the ticket. You type yes for that exact order.
   On paper, `paper.py place` buys 60 at 1,235.20 (the 1,234.50 signal plus
   0.05 % slippage, on the tick) and `paper.py sync` finds the target filled
   on the 10:25 bar: gross ₹642, charges ₹73.51, net ₹568.49. With Kite, Claude makes the three `place_order` calls and
   Claude's own "Allow once / Deny" card asks you each time.
8. **`/trader-alerts`** rings on the stop, the target and at 15:10.

That evening, on a schedule:

- **`/trader-news`** shows RELIANCE up 11.6 % (MOVING) and the headlines on
  its Q2 results; Marico's results filings; Bosch's board meeting on a stock
  split or bonus.
- **`/trader-analyst MARICO`** lays out the quarters to Q1 FY27 from Yahoo,
  finds that day's "Outcome of Board Meeting" filing, and notes that Yahoo
  does not have the Q2 FY27 quarter yet: Claude reads the filing.
- **`/trader-deals today`**: 87 bulk deals worth ₹1,234.97 crore, the biggest
  HDFC Mutual Fund buying ₹135.42 crore of EDELALTS.

## The tools

All standard-library Python. The data tools read public endpoints and are
polite about it. On Windows, type `python` where these say `python3`.

```bash
python3 trader-scanner/scan.py universe                                # the Nifty 500
python3 trader-scanner/scan.py daily                                   # pre-market setups
python3 trader-scanner/scan.py orb --at 09:45                          # opening-range breakouts so far
python3 trader-entry/entry.py check RELIANCE --setup orb               # waiting / triggered / expired
python3 trader-entry/entry.py watch RELIANCE --every 30                # bar by bar until it triggers
python3 trader-exit/exit.py plan --stop or-mid --target 1R --write     # -> trader/plan.json
python3 trader-timemachine/timemachine.py run --write                  # 10,000 replays + the history
python3 trader-budget/size.py --write                                  # -> trader/orders.json
python3 trader-risk/check.py                                           # PASS / BLOCK per order
python3 trader-broker/ticket.py show                                   # the tickets, READY or not
python3 trader-broker/paper.py place --index 1                         # paper: fill an approved ticket
python3 trader-broker/paper.py sync                                    # paper: stop, target or flat-by
python3 trader-alerts/alerts.py add --from-plan                        # stop, target, flat by 15:10
python3 trader-alerts/alerts.py check                                  # rings what hit, once
python3 trader-news/news.py --symbols RELIANCE TCS                     # filings, headlines, results due
python3 trader-analyst/facts.py MARICO                                 # quarters in ₹ crore + latest filing
python3 trader-deals/deals.py today                                    # bulk and block deals, biggest first
python3 trader-deals/deals.py client "hdfc mutual"                     # one client's kept deals
```

```bash
python3 -m unittest discover -s tests -v
```

The tests run offline, on fixtures cut from real data: RELIANCE's 5-minute
bars for the 60 days to November 2 2026, the Nifty 50's 5-minute bars that
day and 3 months of their daily closes, the Nifty 50 list and NSE's equity
list, that evening's NSE announcements (trimmed), Google News, Yahoo
fundamentals for RELIANCE and MARICO, and the day's bulk and block deal
files. They reproduce every number in the example above.

## Fine print

**Not financial advice.** This is software that reads public data and does
arithmetic. It is not a SEBI-registered investment adviser or research
analyst, and it gives no tips. SEBI's own study of FY23 found that about 7 in
10 individual intraday traders in the equity cash market lost money. You can
lose money. Decide for yourself, and talk to a SEBI-registered adviser if you
need advice.

**No trade goes through until you say yes.** Only `/trader-broker` can lead to
an order, and only after `/trader-risk` passes that exact order and you type
yes for it in the chat. Live, set the Kite server's order tools to "Needs
approval" in Claude, never "Always allow", so Claude's own "Allow once / Deny"
card is a second check. No F&O, MIS leverage, CNC delivery or short selling
unless you turn them on.

**Paper first.** `"broker": "paper"` and `"paper": true` are the defaults.
The paper broker fills market orders (entries, stop-losses, the flat-by
sell) 0.05 % worse than the last price, on the tick (`"paper_slippage_pct"`
in the config), and limit orders at their own price. It still has no queue,
no partial fills and no impact from a big order: a paper profit is a
ceiling, not a forecast. `paper.py status --all` totals the record: how many
trades hit the target, the stop or the flat-by, and the charges paid.

**Zerodha Kite.** Zerodha's hosted MCP server (`mcp.kite.trade`) leaves out
the tools that place orders. Placing orders needs the server self-hosted
with your own Kite Connect app. Zerodha has no equity bracket orders and its
GTTs do not take MIS positions, so a bracket here is three orders, and when
one exit leg fills the other must be cancelled. Keys and logins never go in
the chat.

**Square-off.** Brokers close intraday (MIS) positions themselves from about
15:15 to 15:25, at market, and many charge for it. The pack's flat-by is
15:10 so you are out first.

**Charges are an estimate.** Brokerage, STT, exchange charges, SEBI fee,
stamp duty and GST follow a discount broker's intraday schedule; your
contract note is the real number. Change the rates in `trader/config.json`.

**Ticks and circuits.** Prices round to the NSE tick for their band (₹0.01
under ₹250 up to ₹5 above ₹20,000). NSE sets the band monthly, so near a
band edge set `"tick_size"`. Price bands (circuits) and the ASM / GSM lists
are not checked: look at them on your broker's app.

**The Time Machine is a simulation, not a prediction.** It is built from the
stock's own last 60 days of 5-minute bars. Results, a block deal, a circuit
or a headline can do things those 60 days never did.

**A stop is a plan, not a guarantee.** In a fast market, a gap or a circuit,
a stop can fill well past its price. The max loss shown is the loss at the
stop price.

**The data is free and unofficial.** Yahoo Finance's chart endpoint is not an
official API: it can lag, change or rate-limit you, and it often leaves the
15:20 and 15:25 bars empty. Check anything that matters on your broker.

**News, filings and results.** The NSE announcements feed holds about one
day, so trader-news keeps a 90-day archive; run it daily. Google News and
Yahoo's fundamentals are free and unofficial, and Yahoo's quarters lag the
results by days or weeks: the company's filing is the primary source.

**Deals are history, not signals.** Bulk deals (more than 0.5 % of a
company's shares in a day) and block deals (₹25 crore or more in the block
windows, since December 2025) are published after the trades. They say who
and how much, never why. The files hold one day, so the history starts the
day you start running `/trader-deals`.

**The calendar.** NSE's 2026 trading holidays are built in; for 2027 the
tools say the list is unknown until it is added. Muhurat trading is not
supported.

**Taxes.** Intraday equity profits and losses are speculative business
income in India, not capital gains. Nothing here is tax advice.

## Files

```
trader-scanner/scan.py          universe, daily and orb scans
trader-entry/entry.py           the entry timer
trader-exit/exit.py             the exit planner
trader-timemachine/timemachine.py
trader-budget/size.py           sizing with charges; config.example.json
trader-risk/check.py            the rule book
trader-broker/ticket.py         tickets, your yes, the log; Kite place_order calls
trader-broker/paper.py          the paper broker
trader-alerts/alerts.py         alerts and the NSE clock
trader-news/news.py             NSE filings, headlines, results due; the announcement archive
trader-analyst/facts.py         quarterly numbers in ₹ crore and the latest results filing
trader-deals/deals.py           bulk, block, insider and takeover deals
tests/                          offline tests on real NSE fixtures
```

MIT licensed, like the pack it is ported from.
