#!/usr/bin/env python3
"""News monitor for trader-news. Standard library only.

Watches the exchange filings and the headlines for the NSE stocks you watch
or hold, and prints only what is new since the last check, newest first, with
how far each stock has moved today and a warning when a company has its
results due today or on the next trading day.

    python3 news.py                                  # watchlist + plan + portfolio symbols
    python3 news.py --symbols RELIANCE TCS INFY
    python3 news.py --symbols MARICO --all --hours 72  # everything in the last 3 days, seen or not
    python3 news.py --no-headlines                   # exchange filings only
    python3 news.py --no-moves                       # skip the price line per symbol
    python3 news.py --market                         # filings for every NSE stock, headlines for yours

Your symbols, when --symbols is not given: every hit in trader/watchlist.json
(trader-scanner), the symbol in trader/plan.json (trader-exit) and the
positions in trader/portfolio.json. With --market, the filings and RESULTS
DUE cover every company on NSE's equity list as well; headlines and moves
stay on your symbols (one request each, so not 2,000 of them).

Sources:
  - NSE corporate announcements, one feed for the whole market (results,
    board meetings, dividends, management changes, deals, insider and
    takeover disclosures, the exchange asking about a rumour):
    https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml
    It names the company, not the symbol, and holds about one day. Names are
    matched to symbols with NSE's equity list (EQUITY_L.csv, cached a day in
    trader/state/equity_l.csv). Every announcement read is kept for 90 days
    in trader/state/announcements.json, which trader-analyst and trader-deals
    also read, so a filing made while nobody was looking is still found.
  - Google News, India edition, one search per company for the last two days:
    https://news.google.com/rss/search?q="<company>"+when:2d&hl=en-IN&gl=IN&ceid=IN:en
  - The move: Yahoo Finance's chart endpoint (unofficial, can lag), the last
    price against yesterday's close.

Results due: a "Board Meeting Intimation" that mentions financial results and a
meeting date today or on the next trading day prints RESULTS DUE at the top.
Results can land during the session or after the close, and the stock can
gap on them: an intraday trade holds a stop, not a forecast.

Times print in IST. State: trader/state/news.json remembers what you have
seen (30 days), so an item shows once. Offline: --offline DIR reads
nse-announcements.xml, EQUITY_L.csv, gnews-<SYMBOL>.xml and chart-<SYMBOL>.json
from DIR. The tests use it.

Headlines are leads, not facts: open the filing or the story before acting,
and treat nothing here as advice.
"""

import argparse
import csv
import datetime as _dt
import email.utils
import gzip
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ANN_URL = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
EQUITY_URL = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
GNEWS = "https://news.google.com/rss/search?q=%s&hl=en-IN&gl=IN&ceid=IN:en"
CHART = "https://%s.finance.yahoo.com/v8/finance/chart/%s?range=1d&interval=5m"
UA = "Mozilla/5.0 (compatible; india-trader-skill/1.0)"
KEEP_DAYS = 30
ARCHIVE_DAYS = 90
MOVE_PCT = 3.0  # a stock this far from yesterday's close is flagged as moving
IST = _dt.timedelta(hours=5, minutes=30)

NSE_HOLIDAYS = {  # equity segment, NSE's 2026 trading-holiday circular
    "2026-01-26": "Republic Day",
    "2026-03-03": "Holi",
    "2026-03-26": "Shri Ram Navami",
    "2026-03-31": "Shri Mahavir Jayanti",
    "2026-04-03": "Good Friday",
    "2026-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day",
    "2026-05-28": "Bakri Id",
    "2026-06-26": "Muharram",
    "2026-09-14": "Ganesh Chaturthi",
    "2026-10-02": "Mahatma Gandhi Jayanti",
    "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali Balipratipada",
    "2026-11-24": "Prakash Gurpurb Sri Guru Nanak Dev",
    "2026-12-25": "Christmas",
}

# what an exchange filing is about, from its SUBJECT and text
FILING_TAGS = [
    ("results", r"financial results?|\bresults? (?:of|for) the (?:quarter|half|year)|integrated filing- financial"),
    ("board meeting", r"board meeting intimation|prior intimation"),
    ("dividend", r"\bdividend\b|record date"),
    ("bonus or split", r"\bbonus\b|stock split|sub-division"),
    ("people", r"change in directors|\bkmp\b|resignation|appointment|change in management"),
    ("deal", r"acqui(?:re|sition)|amalgamation|\bmerger\b|scheme of arrangement|divest|joint venture"),
    ("fund raise", r"fund raising|\bqip\b|preferential|rights issue|allotment of"),
    ("insider", r"regulation 7\s*\(|prohibition of insider trading|\bsebi \(?pit\)?"),
    ("takeover or pledge", r"regulation (?:29|31)\b|substantial acquisition|\bsast\b|\bpledge|encumbrance"),
    ("legal", r"litigation|dispute|penalt|show cause|tax demand|\bnclt\b|insolvency"),
    ("credit rating", r"credit rating"),
    ("rumour check", r"news verification|clarification sought|clarification on (?:news|price|volume)"),
]
IMPORTANT = {"results", "deal", "takeover or pledge", "legal", "rumour check", "bonus or split"}
# what a headline is about
KEYWORDS = [
    ("earnings", r"\bresults?\b|\bQ[1-4]\b|\bprofit\b|\brevenue\b|\bEPS\b|\bguidance\b|\bEBITDA\b"),
    ("analyst", r"\bupgrade[sd]?\b|\bdowngrade[sd]?\b|target price|price target|\bbuy rating\b|\bsell rating\b"),
    ("legal", r"\bSEBI\b|\bprobe\b|\braid\b|\bcourt\b|\btribunal\b|\bNCLT\b|\bpenalty\b|\bfraud\b"),
    ("deal", r"\bacqui(?:re|res|red|sition)\b|\bmerger\b|\bstake\b|\btakeover\b|\bdeal\b"),
    ("capital", r"\bdividend\b|\bbuyback\b|\bbonus\b|\bsplit\b|\bQIP\b|\bOFS\b|block deal|bulk deal"),
    ("people", r"\bCEO\b|\bMD\b|\bCFO\b|\bresign|\bsteps down\b|\bappoint"),
    ("risk", r"\bdefault\b|\bpledge\b|\bdowngrade\b|\bcircuit\b|\bsuspend"),
    ("macro", r"\bRBI\b|repo rate|\binflation\b|\bGDP\b|\bBudget\b|\bFIIs?\b|\bFPIs?\b|\bcrude\b"),
]
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                      "nov", "dec"), 1)}


class NewsError(Exception):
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
        raise NewsError("--now wants a time like \"2026-11-02 18:00\" (IST) or ...Z (UTC)")
    if d.tzinfo is None:
        return (d - IST).replace(tzinfo=_dt.timezone.utc)
    return d.astimezone(_dt.timezone.utc)


def trading_day(d):
    return d.weekday() < 5 and d.isoformat() not in NSE_HOLIDAYS


def next_trading_day(d):
    nd = d + _dt.timedelta(days=1)
    while not trading_day(nd):
        nd += _dt.timedelta(days=1)
    return nd


# ---------------------------------------------------------------- inputs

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


def watch_from_files(portfolio="trader/portfolio.json", watchlist="trader/watchlist.json",
                     plan="trader/plan.json"):
    """{symbol: name or None}: the scanner's hits, the planned trade and your holdings."""
    out = {}
    wl = load_json(watchlist) or {}
    for h in wl.get("hits", []):
        sym = h.get("symbol") or h.get("ticker")
        if sym:
            out[sym.upper()] = h.get("name")
    pl = load_json(plan) or {}
    if pl.get("symbol"):
        out.setdefault(pl["symbol"].upper(), pl.get("name"))
    pf = load_json(portfolio) or {}
    for p in pf.get("positions", []):
        sym = p.get("ticker") or p.get("symbol")
        if sym:
            out[sym.upper()] = p.get("name") or out.get(sym.upper())
    return out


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
                raise NewsError("offline: no file %s" % path)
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
            raise NewsError("HTTP %s for %s" % (exc.code, url.split("?")[0]))
        except (urllib.error.URLError, OSError) as exc:
            raise NewsError("could not reach %s: %s" % (url.split("/")[2], getattr(exc, "reason", exc)))


def yahoo_symbol(sym):
    s = sym.upper()
    return s if s.endswith((".NS", ".BO")) else s + ".NS"


# ---------------------------------------------------------------- names <-> symbols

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
        raise NewsError("EQUITY_L.csv is empty")
    hdr = [h.strip().upper() for h in rows[0]]
    if "SYMBOL" not in hdr or "SERIES" not in hdr:
        raise NewsError("not NSE's EQUITY_L.csv")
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


# ---------------------------------------------------------------- parsing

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
        raise NewsError("the NSE announcements feed is not valid XML: %s" % exc)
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


def filing_tags(a):
    hay = "%s %s" % (a.get("subject", ""), a.get("text", ""))
    return [label for label, rx in FILING_TAGS if re.search(rx, hay, re.I)]


def meeting_date(a):
    """The board meeting date of an intimation that mentions financial results, or None."""
    if not re.search(r"board meeting", a.get("subject", "") + " " + a.get("text", ""), re.I):
        return None
    if not re.search(r"financial results?", a.get("text", ""), re.I):
        return None
    m = re.search(r"held on (\d{1,2})-([A-Za-z]{3})-(\d{4})", a.get("text", ""))
    if not m or m.group(2).lower() not in MONTHS:
        return None
    return _dt.date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))


def parse_gnews(data, sym):
    """Google News RSS -> headline items. The publisher is the <source> element."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise NewsError("Google News for %s is not valid XML: %s" % (sym, exc))
    out = []
    for it in root.iter("item"):
        title = _text(it, "title")
        source = _text(it, "source") or "Google News"
        if source and title.endswith(" - " + source):
            title = title[:-len(" - " + source)]
        link = _text(it, "link")
        out.append({"id": "gnews:" + (_text(it, "guid") or link), "source": source, "kind": "headline",
                    "symbol": sym, "title": title, "summary": "", "link": link,
                    "time": parse_time(_text(it, "pubDate"))})
    return out


def parse_chart(data, sym):
    """Yahoo chart JSON -> {"symbol", "price", "prev_close", "pct", "time"} or raise."""
    try:
        doc = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
        meta = doc["chart"]["result"][0]["meta"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise NewsError("chart for %s is not usable" % sym)
    price = meta.get("regularMarketPrice")
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    if not price or not prev:
        raise NewsError("chart for %s has no price" % sym)
    when = meta.get("regularMarketTime")
    return {"symbol": sym, "price": round(float(price), 2), "prev_close": round(float(prev), 2),
            "pct": round((float(price) / float(prev) - 1) * 100, 2),
            "time": _dt.datetime.fromtimestamp(when, _dt.timezone.utc) if when else None}


# ---------------------------------------------------------------- the archive (shared with analyst and deals)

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


def announcement_items(anns, watch):
    """Announcements of watched symbols -> news items."""
    out = []
    for a in anns:
        sym = a.get("symbol")
        if sym not in watch:
            continue
        tags = filing_tags(a)
        out.append({"id": "nse:" + (a["link"] or a["company"] + a["text"]), "source": "NSE filing",
                    "kind": "filing", "symbol": sym, "title": "%s: %s" % (a["subject"] or "Announcement", a["text"]),
                    "summary": "", "link": a["link"], "time": a.get("time"), "tags": tags,
                    "important": bool(set(tags) & IMPORTANT), "meeting": meeting_date(a)})
    return out


def results_due(anns, watch, today):
    """{symbol: meeting date} for results meetings of watched symbols, from today on (latest notice wins)."""
    due = {}
    for a in sorted(anns, key=lambda x: x.get("time") or _dt.datetime.min.replace(tzinfo=_dt.timezone.utc)):
        if a.get("symbol") in watch:
            d = meeting_date(a)
            if d and d >= today:
                due[a["symbol"]] = d
    return due


# ---------------------------------------------------------------- headlines and moves

def company_query(sym, name):
    base = re.sub(r"\s+(Limited|Ltd\.?)$", "", (name or sym).strip(), flags=re.I)
    return urllib.parse.quote_plus('"%s" when:2d' % base)


def collect_headlines(fetcher, watch, names, errors):
    items = []
    for s in sorted(watch):
        try:
            data = fetcher.get(GNEWS % company_query(s, watch.get(s) or names.get(s)), "gnews-%s.xml" % s)
            items += parse_gnews(data, s)
        except NewsError as exc:
            if not (fetcher.offline and "no file" in str(exc)):
                errors.append("headlines for %s: %s" % (s, exc))
    return items


def collect_moves(fetcher, watch, errors):
    out = []
    for s in sorted(watch):
        name = "chart-%s.json" % s
        try:
            try:
                data = fetcher.get(CHART % ("query2", urllib.parse.quote(yahoo_symbol(s))), name)
            except NewsError as exc:
                if fetcher.offline or not re.search(r"HTTP (429|5\d\d)", str(exc)):
                    raise
                data = fetcher.get(CHART % ("query1", urllib.parse.quote(yahoo_symbol(s))), name)
            out.append(parse_chart(data, s))
        except NewsError as exc:
            if not (fetcher.offline and "no file" in str(exc)):
                errors.append("price for %s: %s" % (s, exc))
    return out


def mention_patterns(watch, names):
    pats = {}
    for s in watch:
        alts = [r"\b%s\b" % re.escape(s)] if len(s) >= 3 else []
        name = re.sub(r"\s+(Limited|Ltd\.?)$", "", (watch.get(s) or names.get(s) or ""), flags=re.I)
        if len(name) >= 4:
            alts.append(r"\b%s\b" % re.escape(name).replace(r"\ ", r"[\s-]"))
        if alts:
            pats[s] = re.compile("|".join(alts), re.I)
    return pats


def tag(items, watch, names):
    """Which of your symbols each item touches, and what it is about."""
    pats = mention_patterns(watch, names)
    for it in items:
        hay = "%s %s" % (it["title"], it.get("summary") or "")
        touches = {it["symbol"]} if it["symbol"] in watch else set()
        for s, rx in pats.items():
            if rx.search(hay):
                touches.add(s)
        it["touches"] = sorted(touches)
        if it["kind"] == "headline":
            it["tags"] = [label for label, rx in KEYWORDS if re.search(rx, hay)]
            it.setdefault("important", False)
    return items


def dedupe(items):
    """One item per story: same id, or same link, or same title the same day."""
    seen, out = {}, []
    for it in items:
        keys = [it["id"], it["link"],
                "%s|%s" % (re.sub(r"\W+", " ", it["title"].lower()).strip(),
                           it["time"].date() if it["time"] else "")]
        hit = next((seen[k] for k in keys if k and k in seen), None)
        if hit is not None:
            for t in it.get("touches", []):
                if t not in hit["touches"]:
                    hit["touches"].append(t)
            hit["touches"].sort()
            continue
        for k in keys:
            if k:
                seen[k] = it
        out.append(it)
    return out


def fingerprint(it):
    return hashlib.sha1(it["id"].encode("utf-8")).hexdigest()[:16]


def select(items, state, now, hours=48, show_all=False):
    """Items within the window; only unseen ones unless show_all."""
    seen = state.setdefault("seen", {})
    cutoff = now - _dt.timedelta(hours=hours)
    ahead = now + _dt.timedelta(minutes=10)  # a pinned --now: nothing from after it
    out = []
    for it in items:
        if it["time"] is not None and (it["time"] < cutoff or it["time"] > ahead):
            continue
        fp = fingerprint(it)
        it["new"] = fp not in seen
        if it["new"] or show_all:
            out.append(it)
    out.sort(key=lambda i: (i["time"] or now), reverse=True)
    return out


def remember(items, state, now):
    seen = state.setdefault("seen", {})
    stamp = now.isoformat()
    for it in items:
        seen.setdefault(fingerprint(it), stamp)
    cutoff = (now - _dt.timedelta(days=KEEP_DAYS)).isoformat()
    state["seen"] = {k: v for k, v in seen.items() if v >= cutoff}
    state["last_check"] = stamp


# ---------------------------------------------------------------- output

def render_due(due, today):
    out = []
    nxt = next_trading_day(today)
    for s in sorted(due, key=lambda k: (due[k], k)):
        d = due[s]
        if d == today:
            out.append("RESULTS DUE TODAY  %s: board meeting on results %s. The stock can gap on them; "
                       "an intraday trade holds a stop, not a forecast." % (s, d.strftime("%a %d %b")))
        elif d == nxt:
            out.append("RESULTS DUE %s  %s: board meeting on results on the next trading day. Anything held "
                       "past today is held into them." % (d.strftime("%a %d %b").upper(), s))
        else:
            out.append("results ahead  %s: board meeting on results %s." % (s, d.strftime("%a %d %b %Y")))
    return out


def render_moves(moves, move_pct=MOVE_PCT):
    out = []
    for m in moves:
        flag = "MOVING" if abs(m["pct"]) >= move_pct else ""
        when = (" at %s IST" % to_ist(m["time"]).strftime("%H:%M")) if m.get("time") else ""
        out.append("%-10s ₹%s %+.2f%% vs yesterday's close ₹%s%s  %s" % (
            m["symbol"], "{:,.2f}".format(m["price"]), m["pct"], "{:,.2f}".format(m["prev_close"]), when, flag))
    return out


def render(items, errors, now, moves=None, due=None, move_pct=MOVE_PCT):
    today = to_ist(now).date()
    out = render_due(due or {}, today)
    if out:
        out.append("")
    mv = render_moves(moves or [], move_pct)
    if mv:
        out += mv + [""]
    if not items:
        out.append("Nothing new.")
    for it in items:
        when = to_ist(it["time"]).strftime("%Y-%m-%d %H:%M IST") if it["time"] else "time unknown"
        mark = "!" if it.get("important") else " "
        who = ",".join(it["touches"]) or it["symbol"]
        title = it["title"] if len(it["title"]) <= 220 else it["title"][:217] + "..."
        out.append("%s %s  %-10s %-15s %s" % (mark, when, who, it["source"][:15], title))
        extra = []
        if it.get("tags"):
            extra.append("tags: " + ", ".join(it["tags"]))
        extra.append(it["link"])
        out.append("      " + "  ".join(extra))
    for e in errors:
        out.append("note: %s" % e)
    out.append("Checked %s. Filings and headlines are leads, not facts; open them before acting. "
               "Not financial advice." % to_ist(now).strftime("%Y-%m-%d %H:%M IST"))
    return "\n".join(out) + "\n"


def _json_ready(items):
    out = []
    for it in items:
        d = dict(it)
        d["time"] = it["time"].isoformat() if it["time"] else None
        if d.get("meeting"):
            d["meeting"] = d["meeting"].isoformat()
        out.append(d)
    return out


# ---------------------------------------------------------------- main

def main(argv=None):
    for stream in (sys.stdout, sys.stderr):   # the rupee sign on a Windows console
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="News monitor (trader-news): NSE filings and headlines.")
    ap.add_argument("--symbols", "--tickers", nargs="*", dest="symbols",
                    help="default: watchlist + plan + portfolio")
    ap.add_argument("--portfolio", default="trader/portfolio.json")
    ap.add_argument("--watchlist", default="trader/watchlist.json")
    ap.add_argument("--plan", default="trader/plan.json")
    ap.add_argument("--state", default="trader/state/news.json")
    ap.add_argument("--archive", default="trader/state/announcements.json")
    ap.add_argument("--names", default="trader/state/equity_l.csv", help="cached NSE equity list")
    ap.add_argument("--hours", type=float, default=48, help="ignore items older than this")
    ap.add_argument("--all", action="store_true", help="show seen items too")
    ap.add_argument("--no-headlines", action="store_true", help="exchange filings only")
    ap.add_argument("--no-moves", action="store_true", help="skip the price line per symbol")
    ap.add_argument("--move-pct", type=float, default=MOVE_PCT, help="flag a move this big (percent)")
    ap.add_argument("--offline", metavar="DIR")
    ap.add_argument("--now", help="pretend it is this IST time, e.g. \"2026-11-02 18:00\"")
    ap.add_argument("--market", action="store_true",
                    help="filings and RESULTS DUE for every NSE stock; headlines and moves for yours only")
    ap.add_argument("--dry-run", action="store_true", help="do not update the state files")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        now = parse_now(args.now)
        today = to_ist(now).date()
        known = watch_from_files(args.portfolio, args.watchlist, args.plan)
        if args.symbols:
            watch = {s.upper()[:-3] if s.upper().endswith(".NS") else s.upper(): None for s in args.symbols}
            watch.update({s: known[s] for s in watch if known.get(s)})
        else:
            watch = known
        if not watch and not args.market:
            print("news.py: no symbols. Pass --symbols, or run /trader-scanner first (it writes "
                  "trader/watchlist.json).", file=sys.stderr)
            return 2
        fetcher = Fetcher(offline=args.offline)
        errors = []
        names = load_names(fetcher, args.names, today)
        for s in watch:
            if s not in names and not s.endswith(".BO"):
                errors.append("%s is not on NSE's equity list (EQ series): check the symbol" % s)
        by_key = {}
        for s, n in names.items():
            by_key.setdefault(name_key(n), s)
        try:
            fresh = parse_announcements(fetcher.get(ANN_URL, "nse-announcements.xml"))
        except NewsError as exc:
            errors.append("NSE announcements: %s" % exc)
            fresh = []
        for a in fresh:
            a["symbol"] = symbol_for(a["company"], a["link"], names, by_key)
        anns = fresh if args.dry_run else merge_archive(args.archive, fresh, now)
        filing_watch = {**names, **watch} if args.market else watch
        items = announcement_items(anns, filing_watch)
        if not args.no_headlines:
            items += collect_headlines(fetcher, watch, names, errors)
        items = dedupe(tag(items, watch, names))
        state = load_json(args.state) or {}
        shown = select(items, state, now, hours=args.hours, show_all=args.all)
        moves = [] if args.no_moves else collect_moves(fetcher, watch, errors)
        due = results_due(anns, filing_watch, today)
    except NewsError as exc:
        print("news.py: %s" % exc, file=sys.stderr)
        return 2
    if args.json:
        mv = [dict(m, time=m["time"].isoformat() if m.get("time") else None,
                   moving=abs(m["pct"]) >= args.move_pct) for m in moves]
        print(json.dumps({"checked": now.isoformat(), "results_due": {k: v.isoformat() for k, v in due.items()},
                          "moves": mv, "items": _json_ready(shown), "notes": errors}, indent=2, ensure_ascii=False))
    else:
        sys.stdout.write(render(shown, errors, now, moves, due, args.move_pct))
    if not args.dry_run:
        remember(items, state, now)
        save_json(args.state, state)
    return 0 if any(i["new"] for i in shown) else 1


if __name__ == "__main__":
    sys.exit(main())
