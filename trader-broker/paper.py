#!/usr/bin/env python3
"""Paper trading for trader-broker: a simulated broker, so the whole pipeline
runs end to end with no brokerage account and no real money. Standard library only.

    python3 paper.py place --index 1          # fill an approved ticket on paper, at the last price
    python3 paper.py place --index 1 --price 1174.40
    python3 paper.py sync                     # walk the bars: stop, target or flat-by
    python3 paper.py sync --now "2026-10-29 15:10" --offline RELIANCE.json
    python3 paper.py status                   # open paper positions and today's P&L

place     needs your recorded yes (ticket.py approve) for THAT order today; it
          never fills an order on its own. A market order fills at the close
          of the last completed bar (Yahoo, 1-minute bars by default) or at
          --price. A limit buy fills at that price if it is at or under the
          limit, else it waits for sync. A bracket then holds two paper legs
          at the broker: the stop-loss (SL-M) and the target (LIMIT). A sell
          (a flatten ticket) closes the paper position and cancels its legs.
sync      replays each open position bar by bar from its fill: a bar whose
          low reaches the stop fills the stop (at the bar's open if it gapped
          through: a stop is not a guarantee); else a bar whose high reaches
          the target fills the target (at the open if it gapped over); the
          stop is checked first, so a bar that touches both is a loss. At
          flat_by (default 15:10) anything still open is sold at the open of
          the bar that starts then. A limit entry not filled by then is dropped.
status    open positions with their legs, closed ones with P&L after charges.

Slippage: a market fill on paper lands "paper_slippage_pct" (default 0.05 %,
in trader/config.json, or --slippage) worse than the price it is based on,
rounded to the NSE tick away from you (up for a buy, down for a sell). That
covers market entries, a stop-loss (an SL-M becomes a market order when it
triggers), the flat-by sell and a flatten ticket. A LIMIT order (the target
leg, a limit entry) fills at its own price, never better, never worse.
An explicit --price is used as given.

Every fill goes through ticket.py's own records: trader/state/broker.json (so
trader-risk counts today's trades and loss) and trader/portfolio.json (cash,
less the estimated charges of each leg). Paper fills are still kinder than
real ones: no queue, no partial fills, no impact on a big order. Treat a
paper profit as a ceiling.
"""

import argparse
import datetime
import gzip
import json
import math
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ticket  # noqa: E402  (the same folder: one log, one fingerprint)

UA = "Mozilla/5.0 (compatible; india-trader-skill/1.0)"
HOSTS = ("query2", "query1")
INTERVALS = {"1m": 60, "5m": 300}
OPEN = datetime.time(9, 15)
CLOSE = datetime.time(15, 30)
EPOCH = datetime.datetime(1970, 1, 1)
SLIPPAGE_PCT = 0.05   # a market fill lands this much worse than its price, by default
TICK_BANDS = ((250, 0.01), (1000, 0.05), (5000, 0.10), (10000, 0.50), (20000, 1.00))  # NSE, April 2025
TOP_TICK = 5.00
CHARGES = {  # same estimate as trader-budget and trader-risk, per leg here
    "brokerage_pct": 0.03, "brokerage_max": 20.0, "stt_sell_pct": 0.025, "exchange_pct": 0.00297,
    "sebi_per_crore": 10.0, "stamp_buy_pct": 0.003, "gst_pct": 18.0,
}


class PaperError(Exception):
    pass


# ---------------------------------------------------------------- charges, one leg at a time

def charge_rates(cfg):
    c = cfg.get("charges", True)
    if c is False or c is None:
        return None
    rates = dict(CHARGES)
    if isinstance(c, dict):
        for k, v in c.items():
            if k in rates and ticket._f(v) is not None:
                rates[k] = float(v)
    return rates


def leg_charges(side, qty, price, rates):
    """The charges of one executed order: a buy pays stamp duty, a sell pays STT."""
    if not rates or qty <= 0:
        return 0.0
    t = qty * price
    brokerage = min(t * rates["brokerage_pct"] / 100.0, rates["brokerage_max"])
    exch = t * rates["exchange_pct"] / 100.0
    sebi = t * rates["sebi_per_crore"] / 1e7
    tax = t * (rates["stamp_buy_pct"] if side == "buy" else rates["stt_sell_pct"]) / 100.0
    gst = (brokerage + exch + sebi) * rates["gst_pct"] / 100.0
    return round(brokerage + exch + sebi + tax + gst, 2)


# ---------------------------------------------------------------- slippage

def tick_for(price):
    """The NSE tick size for this price's band."""
    for upto, tick in TICK_BANDS:
        if price < upto:
            return tick
    return TOP_TICK


def slippage_pct(a, cfg):
    if getattr(a, "slippage", None) is not None:
        pct = a.slippage
    else:
        pct = cfg.get("paper_slippage_pct", SLIPPAGE_PCT)
    try:
        pct = float(pct or 0)
    except (TypeError, ValueError):
        raise PaperError("paper_slippage_pct must be a number of percent, like 0.05")
    if not 0 <= pct < 5:
        raise PaperError("paper_slippage_pct must be from 0 to under 5 percent, got %s" % pct)
    return pct


def slipped(side, price, pct):
    """A market fill on paper: pct worse than price, on the tick (up for a buy, down for a sell)."""
    if not pct:
        return round(price, 2)
    tick = tick_for(price)
    raw = price * (1 + pct / 100.0) if side == "buy" else price * (1 - pct / 100.0)
    n = round(raw / tick, 6)
    return round((math.ceil(n) if side == "buy" else math.floor(n)) * tick, 2)


# ---------------------------------------------------------------- bars

def yahoo_symbol(sym):
    s = str(sym).strip().upper()
    return s if s.endswith((".NS", ".BO")) else s + ".NS"


def read_text(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return fh.read()
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def fetch(sym, interval):
    last = "no answer"
    path = "/v8/finance/chart/%s?range=1d&interval=%s" % (urllib.parse.quote(yahoo_symbol(sym)), interval)
    for host in HOSTS:
        req = urllib.request.Request("https://%s.finance.yahoo.com%s" % (host, path),
                                     headers={"User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            last = "HTTP %d" % e.code
            e.close()
        except (urllib.error.URLError, OSError) as e:
            last = str(getattr(e, "reason", e))
    raise PaperError("Yahoo did not answer for %s (%s): give --price, or try again" % (sym, last))


def load_bars(sym, interval, offline=None):
    """[{start (naive IST), o, h, l, c}] on the interval grid, oldest first, and the step in seconds."""
    if offline:
        path = offline
        if os.path.isdir(offline):
            path = os.path.join(offline, sym.upper() + ".json")
            if not os.path.exists(path):
                path += ".gz"
        if not os.path.exists(path):
            raise PaperError("no offline chart %s" % path)
        text = read_text(path)
    else:
        text = fetch(sym, interval)
    try:
        r = json.loads(text)["chart"]["result"][0]
    except (ValueError, KeyError, TypeError, IndexError):
        raise PaperError("Yahoo returned something unexpected for %s" % sym)
    meta = r.get("meta") or {}
    if str(meta.get("symbol") or "").upper() not in ("", yahoo_symbol(sym)):
        raise PaperError("the chart holds %s, not %s" % (meta.get("symbol"), sym))
    step = INTERVALS.get(meta.get("dataGranularity") or interval, INTERVALS["5m"])
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0] or {}
    bars = []
    for i, t in enumerate(r.get("timestamp") or []):
        vals = [(q.get(k) or [None] * (i + 1))[i] if i < len(q.get(k) or []) else None
                for k in ("open", "high", "low", "close")]
        if t is None or None in vals or int(t) % step:
            continue
        start = ticket.to_ist(EPOCH + datetime.timedelta(seconds=int(t)))
        if not OPEN <= start.time() < CLOSE:
            continue
        bars.append({"start": start, "o": vals[0], "h": vals[1], "l": vals[2], "c": vals[3]})
    bars.sort(key=lambda b: b["start"])
    return bars, step


def closed_bars(bars, step, now_ist):
    return [b for b in bars if b["start"] + datetime.timedelta(seconds=step) <= now_ist]


def last_price(bars, step, now_ist):
    done = closed_bars(bars, step, now_ist)
    if not done:
        raise PaperError("no completed bar yet at %s IST: give --price" % now_ist.strftime("%H:%M"))
    return round(done[-1]["c"], 2), done[-1]["start"] + datetime.timedelta(seconds=step)


# ---------------------------------------------------------------- the book

def load_book(path):
    return ticket.read_json(path, "paper book", required=False) or {"positions": []}


def hhmm_on(day, text):
    t = ticket.parse_now("%s %s" % (day, text))
    return ticket.to_ist(t)


def sell(a, cfg, book_pos, price, when_ist, reason, now_utc):
    """Close a paper position: the portfolio, the log, and P&L after charges."""
    rates = charge_rates(cfg)
    qty = book_pos["qty"]
    fees = leg_charges("sell", qty, price, rates)
    ticket.apply_fill(a.portfolio, cfg, book_pos["symbol"], "sell", qty, price, book_pos["date"], fees)
    ticket.log_fill(a.state, now_utc, book_pos["date"], book_pos["symbol"], "sell", qty, price,
                    {"paper": True, "reason": reason, "charges": fees})
    gross = round(qty * (price - book_pos["entry"]), 2)
    net = round(gross - book_pos["entry_charges"] - fees, 2)
    book_pos.update(status="closed", exit=price, exit_time=when_ist.strftime("%H:%M"), exit_reason=reason,
                    exit_charges=fees, gross=gross, net=net, legs={})
    return book_pos


def describe_close(p):
    return ("%s %s: sold %d at %s (%s) at %s IST. Gross %s, charges %s, net %s."
            % ("PAPER", p["symbol"], p["qty"], ticket._p(p["exit"]), p["exit_reason"], p["exit_time"],
               ticket._money(p["gross"]), ticket._money(p["entry_charges"] + p["exit_charges"]),
               ticket._money(p["net"])))


# ---------------------------------------------------------------- commands

def cmd_place(a):
    orders, cfg, risk, state, today, now = ticket._load(a)
    if ticket.broker_of(cfg) != "paper":
        raise PaperError("\"broker\" in the config is %r: paper.py only fills paper orders" % cfg.get("broker"))
    order = ticket._pick(orders, a.index)
    rec = ticket.latest(state, ticket.fingerprint(order), today)
    if not rec or rec.get("status") != "approved":
        raise PaperError("order %d has no yes recorded today (ticket.py approve --index %d --reply ...): "
                         "paper or not, nothing fills without it" % (a.index, a.index))
    sym = str(order["symbol"]).upper()
    side = str(order.get("side", "buy")).lower()
    qty = int(float(order["qty"]))
    now_ist = ticket.to_ist(now)
    if a.price is not None:
        px, at = round(float(a.price), 2), now_ist
    else:
        bars, step = load_bars(sym, a.interval, a.offline)
        px, at = last_price(bars, step, now_ist)
    book = load_book(a.book)
    rates = charge_rates(cfg)
    slip = 0.0 if a.price is not None else slippage_pct(a, cfg)
    n = sum(1 for p in book["positions"]) + 1
    pid = "PAPER-%s-%d" % (today.replace("-", ""), n)
    if side == "sell":
        open_pos = [p for p in book["positions"] if p["symbol"] == sym and p["status"] == "open"]
        if not open_pos:
            raise PaperError("no open paper position in %s to sell" % sym)
        ticket.record_result(a, orders, cfg, state, today, now, "placed", pid, "paper fill")
        for p in open_pos:
            sell(a, cfg, p, slipped("sell", px, slip), at, "flatten", now)
            print(describe_close(p))
        ticket.write_json(a.book, book)
        return 0
    plan = order.get("plan") or {}
    typ = str(order.get("type", "market")).lower()
    limit = ticket._f(order.get("limit_price"))
    pos = {"id": pid, "index": a.index, "symbol": sym, "qty": qty, "date": today, "status": "open",
           "stop": ticket._f(order.get("stop_loss_stop_price")) or ticket._f(plan.get("stop")),
           "target": ticket._f(order.get("take_profit_limit_price")) or ticket._f(plan.get("target")),
           "flat_by": plan.get("flat_by") or cfg.get("flat_by") or "15:10", "interval": a.interval}
    ticket.record_result(a, orders, cfg, state, today, now, "placed", pid, "paper order")
    if typ == "limit" and limit and px > limit + 0.005:
        pos.update(status="pending", limit=limit, placed_at=at.strftime("%Y-%m-%d %H:%M"))
        book["positions"].append(pos)
        ticket.write_json(a.book, book)
        print("PAPER %s: buy %d %s, limit %s, waiting (last %s). paper.py sync fills it if the price comes "
              "down to the limit before %s." % (pid, qty, sym, ticket._p(limit), ticket._p(px), pos["flat_by"]))
        return 0
    fill = min(px, limit) if limit else slipped("buy", px, slip)
    fees = leg_charges("buy", qty, fill, rates)
    ticket.apply_fill(a.portfolio, cfg, sym, "buy", qty, fill, today, fees)
    ticket.log_fill(a.state, now, today, sym, "buy", qty, fill, {"paper": True, "charges": fees})
    pos.update(entry=fill, entry_time=at.strftime("%Y-%m-%d %H:%M"), entry_charges=fees,
               legs={"stop_loss": {"type": "SL-M", "trigger": pos["stop"]},
                     "target": {"type": "LIMIT", "price": pos["target"]}} if pos["stop"] else {})
    book["positions"].append(pos)
    ticket.write_json(a.book, book)
    how = ""
    if not limit and slip and fill != px:
        how = " (last %s + %g%% slippage, on the tick)" % (ticket._p(px), slip)
    print("PAPER %s: bought %d %s at %s%s (%s IST), charges %s." % (pid, qty, sym, ticket._p(fill), how,
                                                                     at.strftime("%H:%M"), ticket._money(fees)))
    if pos["legs"]:
        print("Paper legs at the broker: stop-loss SL-M sell at %s, target LIMIT sell at %s; flat by %s IST."
              % (ticket._p(pos["stop"]), ticket._p(pos["target"]), pos["flat_by"]))
    print("Run paper.py sync (every few minutes, or once after %s) to walk the bars. No real order was placed."
          % pos["flat_by"])
    return 0


def walk(pos, bars, step, now_ist):
    """(outcome, price, bar start) for an open position over the bars after its fill, or None."""
    flat = hhmm_on(pos["date"], pos["flat_by"])
    start = datetime.datetime.strptime(pos.get("entry_time") or pos["placed_at"], "%Y-%m-%d %H:%M")
    for b in bars:
        if b["start"] < start or b["start"].date().isoformat() != pos["date"] or b["start"] > now_ist:
            continue
        if b["start"] >= flat:     # the first bar from the flat-by time: out at its open
            return ("flat-by" if pos["status"] == "open" else "expired"), round(b["o"], 2), b["start"]
        if b["start"] + datetime.timedelta(seconds=step) > now_ist:
            break                  # still forming
        if pos["status"] == "pending":
            if b["l"] <= pos["limit"]:
                return "entry", round(min(pos["limit"], b["o"]), 2), b["start"]
            continue
        if pos.get("stop") and b["l"] <= pos["stop"]:
            return "stop", round(min(pos["stop"], b["o"]), 2), b["start"]
        if pos.get("target") and b["h"] >= pos["target"]:
            return "target", round(max(pos["target"], b["o"]), 2), b["start"]
    if now_ist >= flat:
        return ("flat-by" if pos["status"] == "open" else "expired"), None, flat
    return None


def cmd_sync(a):
    cfg = ticket.read_json(a.config, "config", required=False) or {}
    now, today = ticket._clock(a)
    now_ist = ticket.to_ist(now)
    book = load_book(a.book)
    live = [p for p in book["positions"] if p["status"] in ("open", "pending")]
    if not live:
        print("No open paper positions.")
        return 1
    rates = charge_rates(cfg)
    slip = slippage_pct(a, cfg)
    for p in live:
        bars, step = load_bars(p["symbol"], p.get("interval") or a.interval, a.offline)
        for _ in range(2):            # a pending entry can fill and then hit a leg in the same sync
            hit = walk(p, bars, step, now_ist)
            if not hit:
                print("PAPER %s %s: still %s at %s IST (stop %s, target %s)."
                      % (p["id"], p["symbol"], p["status"], now_ist.strftime("%H:%M"),
                         ticket._p(p["stop"]) if p.get("stop") else "-",
                         ticket._p(p["target"]) if p.get("target") else "-"))
                break
            what, px, when = hit
            if what == "expired":
                p.update(status="expired", exit_reason="the limit was not reached by the flat-by time")
                print("PAPER %s %s: the limit %s was never reached; dropped at %s."
                      % (p["id"], p["symbol"], ticket._p(p["limit"]), p["flat_by"]))
                break
            if what == "entry":
                fees = leg_charges("buy", p["qty"], px, rates)
                ticket.apply_fill(a.portfolio, cfg, p["symbol"], "buy", p["qty"], px, p["date"], fees)
                ticket.log_fill(a.state, now, p["date"], p["symbol"], "buy", p["qty"], px,
                                {"paper": True, "charges": fees})
                p.update(status="open", entry=px, entry_time=when.strftime("%Y-%m-%d %H:%M"), entry_charges=fees,
                         legs={"stop_loss": {"type": "SL-M", "trigger": p["stop"]},
                               "target": {"type": "LIMIT", "price": p["target"]}})
                print("PAPER %s %s: the limit filled, bought %d at %s (%s IST)."
                      % (p["id"], p["symbol"], p["qty"], ticket._p(px), when.strftime("%H:%M")))
                continue
            if px is None:
                raise PaperError("no bar at %s for %s to square off at: give paper.py sync a later --now, or "
                                 "flatten with ticket.py" % (p["flat_by"], p["symbol"]))
            if what in ("stop", "flat-by"):      # SL-M and the square-off are market orders; the target is a LIMIT
                px = slipped("sell", px, slip)
            sell(a, cfg, p, px, when, what, now)
            print(describe_close(p))
            break
    ticket.write_json(a.book, book)
    return 0


def cmd_status(a):
    now, today = ticket._clock(a)
    book = load_book(a.book)
    rows = [p for p in book["positions"] if a.all or p["date"] == today]
    if not rows:
        print("No paper positions%s." % ("" if a.all else " today"))
        return 1
    net = 0.0
    for p in rows:
        if p["status"] == "closed":
            print(describe_close(p))
            net += p["net"]
        elif p["status"] == "open":
            print("PAPER %s %s: open, %d at %s since %s; stop %s, target %s, flat by %s."
                  % (p["id"], p["symbol"], p["qty"], ticket._p(p["entry"]), p["entry_time"][11:],
                     ticket._p(p["stop"]) if p.get("stop") else "-",
                     ticket._p(p["target"]) if p.get("target") else "-", p["flat_by"]))
        else:
            print("PAPER %s %s: %s." % (p["id"], p["symbol"], p["status"]))
    closed = [p for p in rows if p["status"] == "closed"]
    if closed:
        how = {k: sum(1 for p in closed if p["exit_reason"] == k) for k in ("target", "stop", "flat-by", "flatten")}
        wins = sum(1 for p in closed if p["net"] > 0)
        fees = sum(p["entry_charges"] + p["exit_charges"] for p in closed)
        print("%d closed: %d at the target, %d at the stop, %d at the flat-by, %d flattened. %d of %d made money "
              "after charges; charges paid %s." % (len(closed), how["target"], how["stop"], how["flat-by"],
                                                   how["flatten"], wins, len(closed), ticket._money(fees)))
    print("Net paper P&L, closed positions, after estimated charges: %s." % ticket._money(net))
    return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):   # the rupee sign on a Windows console
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Paper trading for trader-broker: a simulated broker.")
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("--config", default="trader/config.json")
        p.add_argument("--state", default="trader/state/broker.json")
        p.add_argument("--portfolio", default="trader/portfolio.json")
        p.add_argument("--book", default="trader/state/paper.json")
        p.add_argument("--now", help="pretend it is this IST time, e.g. \"2026-10-29 09:45\"")
        p.add_argument("--today", help="YYYY-MM-DD (default: today in India)")

    p = sub.add_parser("place", help="fill an approved ticket on paper")
    common(p)
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--orders", default="trader/orders.json")
    p.add_argument("--risk", default="trader/state/risk.json")
    p.add_argument("--price", type=float, help="fill at this price instead of the last bar's close")
    p.add_argument("--interval", choices=["1m", "5m"], default="1m")
    p.add_argument("--slippage", type=float, help="percent worse on a market fill (config paper_slippage_pct, 0.05)")
    p.add_argument("--offline", metavar="PATH", help="a saved Yahoo chart (.json/.json.gz) or a folder")
    p = sub.add_parser("sync", help="walk the bars: stop, target or flat-by")
    common(p)
    p.add_argument("--interval", choices=["1m", "5m"], default="1m")
    p.add_argument("--slippage", type=float, help="percent worse on a market fill (config paper_slippage_pct, 0.05)")
    p.add_argument("--offline", metavar="PATH", help="a saved Yahoo chart (.json/.json.gz) or a folder")
    p = sub.add_parser("status", help="paper positions and P&L")
    common(p)
    p.add_argument("--all", action="store_true")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        return {"place": cmd_place, "sync": cmd_sync, "status": cmd_status}[a.cmd](a)
    except (PaperError, ticket.TicketError) as e:
        print("paper.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
