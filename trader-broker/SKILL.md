---
name: trader-broker
description: >-
  Order Executor for NSE / BSE intraday trades. Paper trading by default with a
  built-in paper broker (paper.py), and Zerodha Kite through its MCP server
  when the user goes live; never without the user's yes. Shows each order as
  a plain ticket (a bracket shows its stop-loss, target and the max loss at
  the stop, charges included) plus the exact Kite place_order calls, records
  the yes word for word, fills approved orders on paper and walks the bars
  (stop, target, or out at the 15:10 flat-by), builds the sell ticket that
  closes a day trade before the broker's MIS square-off, records fills, and
  logs each trade's max loss so trader-risk can hold the daily limit. Use when
  the user says "place the order", "buy it", "execute", "paper trade it",
  "send it to Zerodha", "close my position", "flatten", "square off", "get me
  out", "connect Kite", or after /trader-risk passes.
argument-hint: "[order number]"
---

# trader-broker

The Order Executor is the only skill in this pack that can lead to an order,
so it is the strictest. An order goes anywhere, paper or real, only after
these gates, every time, for every order:

1. **trader-risk passed this exact order today** (matched by fingerprint).
2. **The user typed an explicit yes for this one order** in the chat.
3. **Live (Kite) only: the user clicked Allow once** on Claude's own permission
   card, which appears because the order tool is set to "Needs approval".

No yes, no order. Not even on paper: paper is where the habit is built.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows, run the commands with `python` instead of `python3`: the Windows Python installer
does not create a `python3` command, and `python3` there opens the Microsoft Store instead.

```bash
python3 "${CLAUDE_SKILL_DIR}/ticket.py" show                     # every ticket, READY or not
python3 "${CLAUDE_SKILL_DIR}/ticket.py" approve --index 1 --reply "yes"
python3 "${CLAUDE_SKILL_DIR}/paper.py" place --index 1            # paper: fill it at the last bar's close
python3 "${CLAUDE_SKILL_DIR}/paper.py" sync                       # paper: stop, target or flat-by
python3 "${CLAUDE_SKILL_DIR}/paper.py" status                     # paper positions and net P&L
python3 "${CLAUDE_SKILL_DIR}/ticket.py" result --index 1 --status placed --broker-id ID   # live
python3 "${CLAUDE_SKILL_DIR}/ticket.py" fill --symbol RELIANCE --side sell --qty 60 --price 1245.90
python3 "${CLAUDE_SKILL_DIR}/ticket.py" flatten --symbol RELIANCE --qty 60
python3 "${CLAUDE_SKILL_DIR}/ticket.py" log
```

`ticket.py` never talks to a broker. It renders tickets, checks that a reply
is a real yes for that order, builds the flatten ticket, and keeps the log in
`trader/state/broker.json`. `paper.py` is the simulated broker. `--now
"2026-11-02 09:36"` pins the clock (IST); `--offline FILE` replays saved bars.

## What it reads and writes

| file | what |
| --- | --- |
| `trader/orders.json` | the proposed orders (trader-budget writes it; `flatten` replaces it) |
| `trader/state/risk.json` | trader-risk's verdicts; only a PASS from today is READY |
| `trader/state/broker.json` | every yes, no, placed, failed and filled, with each entry's max loss |
| `trader/state/paper.json` | the paper broker's book: open positions, their legs, closed P&L |
| `trader/portfolio.json` | cash and shares, updated by fills (paper fills take their charges out of cash) |
| `trader/config.json` | `"broker"`: `"paper"` (default) or `"kite"`; `"paper"`: true |

## Paper trading (the default)

Zerodha and most Indian brokers have no paper account, so the pack brings
its own. With `"broker": "paper"`:

1. `ticket.py show`, one ticket to the user, their yes, `ticket.py approve`.
2. `paper.py place --index N` fills a market order at the close of the last
   completed bar (1-minute by default), or at `--price`. A limit buy fills if
   the price is at or under the limit, else it waits for `sync`. The bracket
   then holds two paper legs: a stop-loss (SL-M) and a target (LIMIT).
3. `paper.py sync`, on a `/loop` every few minutes or once after 15:10,
   walks the bars from the fill: stop first (at the bar's open if it gapped
   through), then target; at `flat_by` anything open is sold at that bar's
   open. Each leg's charges come out of cash, and the net P&L is logged.

Market fills on paper (the entry, a triggered stop-loss, the flat-by sell, a
flatten) land `"paper_slippage_pct"` worse than the price, 0.05 % by default,
rounded to the tick against you; limit fills (the target) get their own price.
Paper is still kinder than real fills: no queue, no partial fills, no impact.
A paper profit is a ceiling, not a forecast. After a few weeks, `paper.py
status --all` gives the record: target / stop / flat-by counts, how many
trades made money after charges, the charges paid, and the net.

## Going live: Zerodha Kite MCP (when the user decides to)

Zerodha publishes an MCP server, github.com/zerodha/kite-mcp-server. Its
tools include `place_order`, `modify_order`, `cancel_order`, `get_orders`,
`get_positions`, `get_margins`, `get_ltp` and `get_quotes`. The hosted
server at `https://mcp.kite.trade/mcp` leaves out the tools that place or
change orders, so it can read the account and prices but cannot trade. To
place orders the user self-hosts the server with their own Kite Connect app
(`KITE_API_KEY`, `KITE_API_SECRET`); its README has the steps. Then:

- The connection goes in Claude Desktop's config or `.mcp.json` (see
  `claude_desktop_config.example.json` here for the read-only hosted one).
  The user logs in through the server's `login` link, in the browser, never
  in the chat. **API keys and the login never go in the chat.**
- **Tool permissions.** `place_order`, `modify_order`, `cancel_order` and the
  GTT tools: **Needs approval**. Never Always allow. Read-only tools
  (`get_positions`, `get_orders`, `get_ltp`) may be Always allow. In Claude
  Code: `"permissions": {"ask": ["mcp__kite__place_order", "mcp__kite__cancel_order"]}`.
- Set `"broker": "kite"` and, only when the user says so, `"paper": false`.

**No bracket orders at Zerodha.** It retired equity bracket orders in 2020,
and GTT triggers do not take intraday (MIS) positions. So a bracket is three
orders, which the ticket prints one by one:

1. the entry (`MARKET` or `LIMIT`, `product: "MIS"`);
2. once `get_orders` shows the entry COMPLETE, a stop-loss sell
   (`order_type: "SL-M"`, `trigger_price`) and a target sell (`LIMIT`);
3. when one of them fills, `cancel_order` the other one, or it can fill
   against a flat position.

Each of those is its own `place_order` call and its own Allow once card. The
one yes covers that one bracket, and nothing else.

## Steps: the entry

1. `ticket.py show`. Only READY tickets go to the user. A ticket that is NOT
   READY or BLOCKED goes back to `/trader-risk`.
2. Show ONE ticket and ask: "Place this order? Reply yes or no." One order
   per question. Never offer "yes to all".
3. `ticket.py approve --index N --reply "<the user's reply, word for word>"`.
   If it prints "Not recorded", the reply was not an explicit yes for this
   order (for example "sure", "yes to all", or a yes that names a different
   stock or quantity). Ask again. Never turn a reply into a yes yourself.
4. Paper: `paper.py place --index N`. Kite: `place_order` with exactly the
   entry call the ticket printed; Claude's card appears; then `ticket.py
   result --index N --status placed --broker-id <order_id>` (or denied, or
   failed with `--note`). A failed order is not retried without a new check
   and a new yes.

## Steps: while it is open, and out before the square-off

- trader-alerts watches the stop, the target and the flat-by time.
- Paper: `paper.py sync` does the rest. Kite: when a leg fills, record it with
  `ticket.py fill` and cancel the other leg.
- By `flat_by` (15:10 IST) anything still open gets closed. Brokers square off
  MIS positions themselves from about 15:15 to 15:25, at market, and many
  charge a fee for it. Out first:
  1. `ticket.py flatten --symbol RELIANCE --qty 60` (qty from `get_positions`
     or the portfolio) writes a market sell to `trader/orders.json`.
  2. `/trader-risk`: a sell that only closes what the user holds is never
     blocked by the daily limits or the entry window.
  3. `ticket.py show`, then the user's yes for that one order.
  4. Paper: `paper.py place`. Kite: cancel the open SL-M and target legs
     first, then `place_order` the sell, then `result`.

## Example: the worked example, on paper

```
ORDER 1 of 1, PAPER, paper trading (paper.py, no broker)
  BUY 60 RELIANCE (NSE MIS), market, good for today
  stop-loss 1223.10
  target 1245.90
  max loss about ₹757.11 if the stop fills at 1223.10, charges included (it can fill worse in a fast market)
  why: opening-range breakout on RELIANCE: 60 shares, bound by your position cap (60 x 11.40 + ₹73.11 charges = ₹757.11 at the stop)
  READY: trader-risk PASS, waiting for your yes
```

The user replies "yes". `paper.py place` buys 60 at 1235.20: the last price
1234.50 plus 0.05 % slippage, rounded up to the ₹0.10 tick (charges ₹28.51).
`paper.py sync` after the close finds the target filled on the 10:25 bar:
gross ₹642, charges ₹73.51, net ₹568.49.

## What it never does

- Never places or fills an order without the gates, and never two orders on one yes.
- Never places orders from a scheduled or background task: nobody is there to say yes.
  (`paper.py sync` on a loop only walks bars for orders already approved.)
- Never asks for, reads, stores or repeats API keys, passwords, TOTPs or request tokens.
- Never switches `"paper"` to false or `"broker"` to kite. The user does that themselves.
- Never places F&O, CNC delivery or short orders on its own.
- Never promises a fill price: a market order and a stop fill at whatever the market gives.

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
