#!/usr/bin/env python3
"""Big-money tracker for trader-deals. Standard library only.

Who bought or sold a lot of a stock, from the NSE's public records: the day's
bulk and block deals, and the insider-trading and takeover disclosures that
companies file with the exchange.

    python3 deals.py today                     # today's bulk and block deals, biggest first
    python3 deals.py new                       # only deals not shown before (for a schedule)
    python3 deals.py watch                     # deals and disclosures in your symbols
    python3 deals.py symbol RELIANCE           # everything kept for one symbol
    python3 deals.py client "GOLDMAN"          # every kept deal by a client name
    python3 deals.py disclosures --days 7      # insider and takeover filings

What the records are:
  - A bulk deal is a trade in which one client bought or sold more than 0.5 %
    of a company's listed shares on one day, in the normal market. The
    exchange publishes the day's list after the close:
    https://archives.nseindia.com/content/equities/bulk.csv
  - A block deal is a single trade of at least ₹25 crore (the minimum since
    December 2025) in the special block windows (8:45 to 9:00 AM and a short
    afternoon window), at a price close to the reference price:
    https://archives.nseindia.com/content/equities/block.csv
  - Insider disclosures (SEBI's Prohibition of Insider Trading rules,
    Regulation 7: promoters, directors and employees report their trades)
    and takeover disclosures (SEBI's SAST rules, Regulations 29 and 31: crossing
    5 % and every 2 % after, and promoter pledges) come from the NSE
    announcements archive that trader-news keeps (90 days), plus a fresh read of
    https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml

Both files hold ONE day. History builds up from the first day you run this
tool: every deal is kept in trader/state/deals.json (365 days). Run it once
an evening (a scheduled task) to keep the record.

These are public disclosures, published after the trades. They are not inside
information, and they do not say why anyone traded: a fund can sell for its
own reasons, a buyer can be a market maker. Value = quantity x price.
Offline: --offline DIR reads bulk.csv, block.csv, nse-announcements.xml and
EQUITY_L.csv(.gz). The tests use it.
"""

import argparse
import csv
import datetime as _dt
import email.utils
import gzip
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

BULK_URL = "https://archives.nseindia.com/content/equities/bulk.csv"
BLOCK_URL = "https://archives.nseindia.com/content/equities/block.csv"
ANN_URL = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
EQUITY_URL = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
UA = "Mozilla/5.0 (compatible; india-trader-skill/1.0)"
KEEP_DAYS = 365
ARCHIVE_DAYS = 90
CRORE = 1e7
IST = _dt.timedelta(hours=5, minutes=30)
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                      "nov", "dec"), 1)}
INSIDER = r"regulation 7\s*\(|prohibition of insider trading|\bsebi \(?pit\)?"
TAKEOVER = r"regulation (?:29|31)\b|substantial acquisition|\bsast\b|\bpledge|encumbrance"


class DealsError(Exception):
    pass


# ---------------------------------------------------------------- time (IST)

def to_ist(utc):
    """Aware or naive UTC -> naive IST. India keeps UTC+5:30 all year: no daylight time."""
    if utc.tzinfo is not None:
        utc = utc.astimezone(_dt.timezone.utc)
    return utc.replace(tzinfo=None) + IST


def parse_now(text):
    """--now -> aware UTC. A time without an offset is IST."""
    if not text:
        return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0)
    try:
        d = _dt.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        raise DealsError("--now wants a time like \"2026-11-02 18:00\" (IST) or ...Z (UTC)")
    if d.tzinfo is None:
        return (d - IST).replace(tzinfo=_dt.timezone.utc)
    return d.astimezone(_dt.timezone.utc)


# ---------------------------------------------------------------- fetching

class Fetcher(object):
    def __init__(self, offline=None, pause=0.4):
        self.offline = offline
        self.pause = pause
        self._last = 0.0

    def get(self, url, name):
        if self.offline:
            path = os.path.join(self.offline, name)
            if not os.path.isfile(path) and os.path.isfile(path + ".gz"):
                with gzip.open(path + ".gz", "rb") as fh:
                    return fh.read()
            if not os.path.isfile(path):
                raise DealsError("offline: no file %s" % path)
            with open(path, "rb") as fh:
                return fh.read()
        gap = time.time() - self._last
        if gap < self.pause:
            time.sleep(self.pause - gap)
        self._last = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
                return data
        except urllib.error.HTTPError as exc:
            raise DealsError("HTTP %s for %s" % (exc.code, url.split("?")[0]))
        except (urllib.error.URLError, OSError) as exc:
            raise DealsError("could not reach %s: %s" % (url.split("/")[2], getattr(exc, "reason", exc)))


# ---------------------------------------------------------------- the deals

def parse_deals(text, kind):
    """bulk.csv / block.csv -> [{date, symbol, name, client, side, qty, price, value, kind, remarks}]."""
    rows = list(csv.reader(io.StringIO(text.replace("\r", ""))))
    if not rows:
        return []
    hdr = [h.strip().lower() for h in rows[0]]

    def col(*names):
        for n in names:
            for i, h in enumerate(hdr):
                if h.startswith(n):
                    return i
        raise DealsError("%s.csv has no %r column (header: %s)" % (kind, names[0], ",".join(hdr)))
    i_date, i_sym, i_name = col("date"), col("symbol"), col("security name")
    i_client, i_side, i_qty, i_px = col("client name"), col("buy/sell"), col("quantity"), col("trade price")
    i_rem = hdr.index("remarks") if "remarks" in hdr else None
    out = []
    for r in rows[1:]:
        if not r or not r[0].strip() or r[0].strip().upper() == "NO RECORDS":
            continue
        m = re.match(r"^(\d{1,2})-([A-Za-z]{3})-(\d{4})$", r[i_date].strip())
        if not m or m.group(2).lower() not in MONTHS:
            continue
        try:
            qty = int(float(r[i_qty].replace(",", "")))
            px = float(r[i_px].replace(",", ""))
        except ValueError:
            continue
        rem = r[i_rem].strip() if i_rem is not None and i_rem < len(r) else ""
        out.append({"date": _dt.date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))).isoformat(),
                    "symbol": r[i_sym].strip().upper(), "name": " ".join(r[i_name].split()),
                    "client": " ".join(r[i_client].split()), "side": r[i_side].strip().upper(),
                    "qty": qty, "price": px, "value": round(qty * px, 2), "kind": kind,
                    "remarks": "" if rem == "-" else rem})
    return out


def deal_id(d):
    return "|".join(str(d[k]) for k in ("kind", "date", "symbol", "client", "side", "qty", "price"))


def merge_history(path, fresh, now, days=KEEP_DAYS):
    """Keep every deal seen in trader/state/deals.json; returns (all deals, ids that were new)."""
    doc = load_json(path) or {}
    keep = {deal_id(d): d for d in doc.get("deals", [])}
    new = [deal_id(d) for d in fresh if deal_id(d) not in keep]
    for d in fresh:
        keep[deal_id(d)] = d
    cutoff = (to_ist(now).date() - _dt.timedelta(days=days)).isoformat()
    deals = sorted((d for d in keep.values() if d["date"] >= cutoff), key=lambda d: (d["date"], d["value"]),
                   reverse=True)
    save_json(path, {"updated": now.isoformat(), "deals": deals})
    return deals, set(new)


def crore(v):
    """₹ crore with two decimals and Indian grouping: 412345678 -> "41.23"."""
    s = "%.2f" % abs(v / CRORE)
    whole, frac = s.split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail]) + "." + frac


def group_symbol(deals):
    """Net by symbol and side: {symbol: {"BUY": value, "SELL": value}}."""
    out = {}
    for d in deals:
        out.setdefault(d["symbol"], {"BUY": 0.0, "SELL": 0.0})[d["side"] if d["side"] in ("BUY", "SELL") else "BUY"] \
            += d["value"]
    return out


# ---------------------------------------------------------------- disclosures (same parser as trader-news)

def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _text(el, name):
    for c in el.iter():
        if _local(c.tag) == name:
            return (c.text or "").strip()
    return ""


def parse_time(value):
    """RFC 822 (RSS) or ISO 8601 -> aware UTC datetime, or None."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        d = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        d = None
    if d is None:
        try:
            d = _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=_dt.timezone.utc)
    return d.astimezone(_dt.timezone.utc)


def parse_nse_time(value):
    """"02-Nov-2026 22:17:23" (IST) -> aware UTC, or None."""
    m = re.match(r"^\s*(\d{1,2})-([A-Za-z]{3})-(\d{4})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?", value or "")
    if not m or m.group(2).lower() not in MONTHS:
        return None
    local = _dt.datetime(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)), int(m.group(4)),
                         int(m.group(5)), int(m.group(6) or 0))
    return (local - IST).replace(tzinfo=_dt.timezone.utc)


def parse_announcements(data):
    """NSE announcements RSS -> [{company, link, text, subject, time}]."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise DealsError("the NSE announcements feed is not valid XML: %s" % exc)
    out = []
    for it in root.iter("item"):
        desc = _text(it, "description")
        text, _, subject = desc.rpartition("|SUBJECT:")
        if not _:
            text, subject = desc, ""
        out.append({"company": " ".join(_text(it, "title").split()), "link": _text(it, "link"),
                    "text": " ".join(text.split()), "subject": subject.strip(),
                    "time": parse_nse_time(_text(it, "pubDate"))})
    return out


def name_key(name):
    """"Procter & Gamble Health Limited" -> "procter and gamble health"."""
    s = " ".join(str(name or "").lower().replace("&amp;", "&").replace("&", " and ").split())
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\b(the|limited|ltd|ltd\.)\b", " ", s)
    return " ".join(s.split())


def parse_equity_list(text):
    """NSE's EQUITY_L.csv -> {SYMBOL: company name}, EQ series only."""
    rows = list(csv.reader(io.StringIO(text.replace("\r", ""))))
    if not rows:
        raise DealsError("EQUITY_L.csv is empty")
    hdr = [h.strip().upper() for h in rows[0]]
    if "SYMBOL" not in hdr or "SERIES" not in hdr:
        raise DealsError("not NSE's EQUITY_L.csv")
    i_sym, i_ser, i_name = hdr.index("SYMBOL"), hdr.index("SERIES"), hdr.index("NAME OF COMPANY")
    out = {}
    for r in rows[1:]:
        if len(r) > i_name and r[i_ser].strip().upper() == "EQ":
            out[r[i_sym].strip().upper()] = " ".join(r[i_name].split())
    return out


def load_names(fetcher, cache, today):
    """{SYMBOL: name} from EQUITY_L.csv, cached a day in trader/state/equity_l.csv."""
    if not fetcher.offline and cache and os.path.isfile(cache):
        stamp = _dt.date.fromtimestamp(os.path.getmtime(cache))
        if stamp >= today:
            with open(cache, encoding="utf-8", errors="replace") as fh:
                return parse_equity_list(fh.read())
    text = fetcher.get(EQUITY_URL, "EQUITY_L.csv").decode("utf-8", "replace")
    names = parse_equity_list(text)
    if not fetcher.offline and cache:
        folder = os.path.dirname(cache)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(cache, "w", encoding="utf-8") as fh:
            fh.write(text)
    return names


def symbol_for(company, link, names, by_key):
    """The NSE symbol of an announcement: by company name, else the code in the filing's file name."""
    sym = by_key.get(name_key(company))
    if sym:
        return sym
    m = re.search(r"/corporate/([A-Za-z0-9&-]+?)_\d{14}", link or "")
    if m:
        code = m.group(1).upper()
        for c in (code, code.rstrip("0123456789")):
            if c in names:
                return c
    return None


def load_json(path):
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def save_json(path, doc):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def _json_ann(a):
    return dict(a, time=a["time"].isoformat() if a.get("time") else None)


def merge_archive(path, fresh, now, days=ARCHIVE_DAYS):
    """Add today's announcements to trader/state/announcements.json; returns every kept one (time as datetime)."""
    doc = load_json(path) or {}
    keep = {}
    for a in doc.get("items", []):
        a = dict(a, time=parse_time(a.get("time")))
        keep[a["link"] or (a["company"] + a["text"])] = a
    for a in fresh:
        keep[a["link"] or (a["company"] + a["text"])] = a
    cutoff = now - _dt.timedelta(days=days)
    items = [a for a in keep.values() if a.get("time") is None or a["time"] >= cutoff]
    items.sort(key=lambda a: a.get("time") or now, reverse=True)
    save_json(path, {"updated": now.isoformat(), "source": ANN_URL,
                     "items": [_json_ann(a) for a in items]})
    return items


def disclosure_kind(a):
    hay = "%s %s" % (a.get("subject", ""), a.get("text", ""))
    if re.search(INSIDER, hay, re.I):
        return "insider"
    if re.search(TAKEOVER, hay, re.I):
        return "takeover or pledge"
    return None


def disclosures(anns, symbols=None, since=None):
    out = []
    for a in anns:
        kind = disclosure_kind(a)
        if not kind or (symbols is not None and a.get("symbol") not in symbols):
            continue
        if since and a.get("time") and a["time"] < since:
            continue
        out.append(dict(a, kind=kind))
    return out


# ---------------------------------------------------------------- inputs

def watch_from_files(portfolio="trader/portfolio.json", watchlist="trader/watchlist.json",
                     plan="trader/plan.json"):
    out = set()
    for h in (load_json(watchlist) or {}).get("hits", []):
        if h.get("symbol"):
            out.add(h["symbol"].upper())
    pl = load_json(plan) or {}
    if pl.get("symbol"):
        out.add(pl["symbol"].upper())
    for p in (load_json(portfolio) or {}).get("positions", []):
        sym = p.get("ticker") or p.get("symbol")
        if sym:
            out.add(sym.upper())
    return out


# ---------------------------------------------------------------- output

def deal_line(d, watch=(), new=False):
    mark = "*" if d["symbol"] in watch else " "
    return "%s %s %-5s %-12s %-4s %12s @ %10s = ₹%9s cr  %s%s%s" % (
        mark, d["date"], d["kind"], d["symbol"][:12], d["side"], "{:,}".format(d["qty"]),
        "{:,.2f}".format(d["price"]), crore(d["value"]), d["client"][:48],
        ("  (%s)" % d["remarks"]) if d["remarks"] else "", "  NEW" if new else "")


def disclosure_line(a):
    when = to_ist(a["time"]).strftime("%Y-%m-%d %H:%M IST") if a.get("time") else "time unknown"
    text = a["text"] if len(a["text"]) <= 160 else a["text"][:157] + "..."
    who = a.get("symbol") or a.get("company", "?")[:24]   # SME and debt issuers are not on the EQ list
    return "  %s  %-12s %-18s %s\n      %s" % (when, who, a["kind"], text, a["link"])


FOOT = ("Public disclosures, published after the trades: not inside information, and not a reason. "
        "Not financial advice.")


# ---------------------------------------------------------------- commands

def fetch_today(fetcher):
    deals, notes = [], []
    for url, name, kind in ((BULK_URL, "bulk.csv", "bulk"), (BLOCK_URL, "block.csv", "block")):
        try:
            deals += parse_deals(fetcher.get(url, name).decode("utf-8", "replace"), kind)
        except DealsError as exc:
            notes.append("%s deals: %s" % (kind, exc))
    return deals, notes


def load_anns(a, fetcher, now):
    names = load_names(fetcher, a.names, to_ist(now).date())
    by_key = {}
    for s, n in names.items():
        by_key.setdefault(name_key(n), s)
    try:
        fresh = parse_announcements(fetcher.get(ANN_URL, "nse-announcements.xml"))
    except DealsError as exc:
        fresh = []
        print("note: NSE announcements: %s (using the archive only)" % exc)
    for x in fresh:
        x["symbol"] = symbol_for(x["company"], x["link"], names, by_key)
    return fresh if a.offline else merge_archive(a.archive, fresh, now)


def cmd_today(a, fetcher, now, only_new=False):
    fresh, notes = fetch_today(fetcher)
    _, new_ids = merge_history(a.history, fresh, now)
    watch = watch_from_files(a.portfolio, a.watchlist, a.plan)
    shown = [d for d in fresh if not only_new or deal_id(d) in new_ids]
    shown.sort(key=lambda d: -d["value"])
    if a.json:
        print(json.dumps({"deals": shown, "notes": notes}, indent=2, ensure_ascii=False))
        return 0 if shown else 1
    day = fresh[0]["date"] if fresh else "-"
    bulk = [d for d in fresh if d["kind"] == "bulk"]
    block = [d for d in fresh if d["kind"] == "block"]
    print("NSE deals for %s: %d bulk (%s cr), %d block (%s cr)%s." % (
        day, len(bulk), "₹" + crore(sum(d["value"] for d in bulk)), len(block),
        "₹" + crore(sum(d["value"] for d in block)), (", %d new since the last run" % len(new_ids)) if only_new else ""))
    if not shown:
        print("Nothing new." if only_new else "No deals.")
    for d in shown[:a.show]:
        print(deal_line(d, watch))
    if len(shown) > a.show:
        print("  ... and %d more (--show N, or deals.py symbol / client to search)." % (len(shown) - a.show))
    hit = sorted({d["symbol"] for d in shown} & watch)
    if hit:
        print("* in your watchlist, plan or portfolio: %s" % ", ".join(hit))
    for n in notes:
        print("note: " + n)
    print(FOOT)
    return 0 if shown else 1


def cmd_symbol(a, fetcher, now, symbols, label):
    hist = (load_json(a.history) or {}).get("deals", [])
    deals = [d for d in hist if d["symbol"] in symbols]
    anns = load_anns(a, fetcher, now)
    disc = disclosures(anns, symbols, now - _dt.timedelta(days=a.days))
    if a.json:
        print(json.dumps({"deals": deals, "disclosures": [_json_ann(x) for x in disc]}, indent=2,
                         ensure_ascii=False))
        return 0 if deals or disc else 1
    print("%s: %d deal(s) kept, %d insider or takeover disclosure(s) in the last %d days." % (
        label, len(deals), len(disc), a.days))
    for s, v in sorted(group_symbol(deals).items()):
        print("  %-12s bought ₹%s cr, sold ₹%s cr in the kept deals" % (s, crore(v["BUY"]), crore(v["SELL"])))
    for d in deals[:a.show]:
        print(deal_line(d))
    for x in disc[:a.show]:
        print(disclosure_line(x))
    if not hist:
        print("The deal history is empty: deals.py today builds it, one day at a time.")
    print(FOOT)
    return 0 if deals or disc else 1


def cmd_client(a, now):
    hist = (load_json(a.history) or {}).get("deals", [])
    q = a.name.lower()
    deals = [d for d in hist if q in d["client"].lower()]
    if a.json:
        print(json.dumps({"deals": deals}, indent=2, ensure_ascii=False))
        return 0 if deals else 1
    clients = sorted({d["client"] for d in deals})
    print("%d deal(s) by clients matching %r (%s) in %d day(s) of kept history." % (
        len(deals), a.name, ", ".join(clients[:5]) + (" ..." if len(clients) > 5 else ""),
        len({d["date"] for d in hist})))
    for d in deals[:a.show]:
        print(deal_line(d))
    print(FOOT)
    return 0 if deals else 1


def cmd_disclosures(a, fetcher, now):
    anns = load_anns(a, fetcher, now)
    disc = disclosures(anns, None, now - _dt.timedelta(days=a.days))
    if a.json:
        print(json.dumps({"disclosures": [_json_ann(x) for x in disc]}, indent=2, ensure_ascii=False))
        return 0 if disc else 1
    print("%d insider or takeover disclosure(s) in the last %d days of NSE announcements this tool has seen."
          % (len(disc), a.days))
    for x in disc[:a.show]:
        print(disclosure_line(x))
    print(FOOT)
    return 0 if disc else 1


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):   # the rupee sign on a Windows console
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Big-money tracker (trader-deals): bulk, block and insider deals.")
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("--history", default="trader/state/deals.json")
        p.add_argument("--archive", default="trader/state/announcements.json")
        p.add_argument("--names", default="trader/state/equity_l.csv")
        p.add_argument("--portfolio", default="trader/portfolio.json")
        p.add_argument("--watchlist", default="trader/watchlist.json")
        p.add_argument("--plan", default="trader/plan.json")
        p.add_argument("--days", type=int, default=30, help="disclosures from the last N days")
        p.add_argument("--show", type=int, default=40)
        p.add_argument("--offline", metavar="DIR")
        p.add_argument("--now", help="pretend it is this IST time, e.g. \"2026-11-02 18:00\"")
        p.add_argument("--json", action="store_true")

    for name, help_ in (("today", "today's bulk and block deals"), ("new", "only deals not shown before"),
                        ("watch", "deals and disclosures in your symbols"),
                        ("disclosures", "insider and takeover filings")):
        common(sub.add_parser(name, help=help_))
    p = sub.add_parser("symbol", help="everything kept for some symbols")
    p.add_argument("symbols", nargs="+")
    common(p)
    p = sub.add_parser("client", help="kept deals by a client name")
    p.add_argument("name")
    common(p)
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        now = parse_now(a.now)
        fetcher = Fetcher(offline=a.offline)
        if a.cmd in ("today", "new"):
            return cmd_today(a, fetcher, now, only_new=a.cmd == "new")
        if a.cmd == "symbol":
            syms = {s.upper()[:-3] if s.upper().endswith(".NS") else s.upper() for s in a.symbols}
            return cmd_symbol(a, fetcher, now, syms, ", ".join(sorted(syms)))
        if a.cmd == "watch":
            watch = watch_from_files(a.portfolio, a.watchlist, a.plan)
            if not watch:
                raise DealsError("no symbols to watch: run /trader-scanner, or use deals.py symbol SYM")
            return cmd_symbol(a, fetcher, now, watch, "Your symbols")
        if a.cmd == "client":
            return cmd_client(a, now)
        return cmd_disclosures(a, fetcher, now)
    except DealsError as e:
        print("deals.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
