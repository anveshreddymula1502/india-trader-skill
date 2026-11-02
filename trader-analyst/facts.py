#!/usr/bin/env python3
"""Earnings reader for trader-analyst. Standard library only.

Lays out a company's reported numbers, quarter by quarter, in rupees crore:
revenue, gross, operating and net margins, net profit, diluted EPS, and growth
against the same quarter a year earlier. Then it finds the company's newest
results filing on the NSE (the outcome of the board meeting, the results
press release or the integrated financial filing), saves the PDF, and says
when the filing is newer than the numbers, so Claude reads the filing itself.

    python3 facts.py MARICO
    python3 facts.py RELIANCE TCS --quarters 8
    python3 facts.py MARICO --json
    python3 facts.py MARICO UPL --metrics trader/metrics.json
    python3 facts.py MARICO --no-download          # list the filing, do not save the PDF

Sources:
  - Numbers: Yahoo Finance's fundamentals time series (unofficial, free),
    quarterly and annual TotalRevenue, GrossProfit, OperatingIncome,
    NetIncome and DilutedEPS for RELIANCE.NS:
    https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/<SYM>.NS?type=...
    It lags: a quarter reported today can take days or weeks to show up, and
    a quarter can be missing. Missing quarters are gaps, never filled in.
    Yahoo does not say whether a figure is consolidated or standalone.
  - Filings: NSE's corporate announcements feed, plus the 90-day archive that
    trader-news keeps in trader/state/announcements.json:
    https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml
    The newest results day's filings for the company are listed, and the best
    one (an integrated financial filing, the outcome of the board meeting,
    then a release that mentions the financial results) is saved to
    trader/filings/. The quarter it covers is read from its text ("quarter
    ended September 30, 2026"), else taken as the last quarter end before
    the filing date.
  - The next results: the latest "Board Meeting Intimation" that mentions
    financial results, from the same archive.

Quarters follow India's April to March year: the quarter ending 30 September
2026 is Q2 FY27. ₹1 crore = ₹10 million. Offline: --offline DIR reads
fundamentals-<SYMBOL>.json, nse-announcements.xml and EQUITY_L.csv(.gz).

Numbers only: this tool never says whether a stock is a buy.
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
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

FUND_URL = ("https://%s.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/%s"
            "?type=%s&period1=%d&period2=%d")
ANN_URL = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
EQUITY_URL = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
UA = "Mozilla/5.0 (compatible; india-trader-skill/1.0)"
ARCHIVE_DAYS = 90
FIELDS = ("TotalRevenue", "GrossProfit", "OperatingIncome", "NetIncome", "DilutedEPS")
KEYS = {"TotalRevenue": "revenue", "GrossProfit": "gross_profit", "OperatingIncome": "operating_income",
        "NetIncome": "net_income", "DilutedEPS": "eps_diluted"}
CRORE = 1e7
IST = _dt.timedelta(hours=5, minutes=30)
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                      "nov", "dec"), 1)}
NOT_RESULTS = r"audio recording|video recording|transcript|con\.? call|conference call|analyst/investor meet"


class FactsError(Exception):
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
        raise FactsError("--now wants a time like \"2026-11-02 18:00\" (IST) or ...Z (UTC)")
    if d.tzinfo is None:
        return (d - IST).replace(tzinfo=_dt.timezone.utc)
    return d.astimezone(_dt.timezone.utc)


def _date(s):
    return _dt.date.fromisoformat(str(s)[:10])


def fiscal_label(end):
    """2026-09-30 -> "Q2 FY27" (India's April to March year)."""
    d = _date(end)
    q = {6: 1, 9: 2, 12: 3, 3: 4}.get(d.month)
    fy = d.year + 1 if d.month >= 4 else d.year
    return ("Q%d FY%02d" % (q, fy % 100)) if q else d.isoformat()


def quarter_end_before(d):
    """The last calendar quarter end strictly before date d."""
    for back in range(0, 400):
        x = d - _dt.timedelta(days=back + 1)
        if (x.month, x.day) in ((3, 31), (6, 30), (9, 30), (12, 31)):
            return x
    return None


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
                raise FactsError("offline: no file %s" % path)
            with open(path, "rb") as fh:
                return fh.read()
        gap = time.time() - self._last
        if gap < self.pause:
            time.sleep(self.pause - gap)
        self._last = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
                return data
        except urllib.error.HTTPError as exc:
            raise FactsError("HTTP %s for %s" % (exc.code, url.split("?")[0]))
        except (urllib.error.URLError, OSError) as exc:
            raise FactsError("could not reach %s: %s" % (url.split("/")[2], getattr(exc, "reason", exc)))


def yahoo_symbol(sym):
    s = sym.upper()
    return s if s.endswith((".NS", ".BO")) else s + ".NS"


# ---------------------------------------------------------------- the numbers

def fund_types():
    return ",".join(p + f for p in ("quarterly", "annual") for f in FIELDS)


def fetch_fundamentals(fetcher, sym, now):
    name = "fundamentals-%s.json" % sym
    last = None
    for host in ("query2", "query1"):
        try:
            return fetcher.get(FUND_URL % (host, urllib.parse.quote(yahoo_symbol(sym)), fund_types(),
                                           int(now.timestamp()) - 6 * 366 * 86400, int(now.timestamp())), name)
        except FactsError as exc:
            last = exc
            if fetcher.offline or not re.search(r"HTTP (429|5\d\d)", str(exc)):
                break
    raise last


def parse_fundamentals(data):
    """Yahoo time series JSON -> {"quarterly": {key: {end: value}}, "annual": {...}, "currency"}."""
    try:
        doc = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
        results = doc["timeseries"]["result"] or []
    except (ValueError, KeyError, TypeError):
        raise FactsError("Yahoo returned something unexpected for the fundamentals")
    out = {"quarterly": {k: {} for k in KEYS.values()}, "annual": {k: {} for k in KEYS.values()}, "currency": None}
    for r in results:
        typ = ((r.get("meta") or {}).get("type") or [""])[0]
        for period in ("quarterly", "annual"):
            if typ.startswith(period) and typ[len(period):] in KEYS:
                key = KEYS[typ[len(period):]]
                for v in r.get(typ) or []:
                    if not v or not v.get("asOfDate") or (v.get("reportedValue") or {}).get("raw") is None:
                        continue
                    out[period][key][v["asOfDate"]] = float(v["reportedValue"]["raw"])
                    out["currency"] = out["currency"] or v.get("currencyCode")
    return out


def _yoy_match(series_, end, days=365, slack=10):
    target = _date(end) - _dt.timedelta(days=days)
    best = None
    for e in series_:
        gap = abs((_date(e) - target).days)
        if gap <= slack and (best is None or gap < best[0]):
            best = (gap, e)
    return series_[best[1]] if best else None


def pct(a, b):
    if a is None or b in (None, 0):
        return None
    return round(100.0 * (a - b) / abs(b), 1)


def margin(part, whole):
    if part is None or not whole:
        return None
    return round(100.0 * part / whole, 1)


def analyse(f, quarters=6):
    """Every number in the report, as a dict."""
    s = f["quarterly"]
    if not s["revenue"] and not s["net_income"]:
        raise FactsError("Yahoo has no quarterly revenue or net profit for this symbol")
    ends = sorted(set(s["revenue"]) | set(s["net_income"]), reverse=True)[:quarters]
    rows = []
    for end in ends:
        r, gp, oi, ni, eps = (s[k].get(end) for k in ("revenue", "gross_profit", "operating_income",
                                                         "net_income", "eps_diluted"))
        rows.append({
            "end": end, "fiscal": fiscal_label(end),
            "revenue": r, "gross_profit": gp, "operating_income": oi, "net_income": ni,
            "eps_diluted": round(eps, 2) if eps is not None else None,
            "gross_margin": margin(gp, r), "operating_margin": margin(oi, r), "net_margin": margin(ni, r),
            "revenue_yoy": pct(r, _yoy_match(s["revenue"], end)),
            "net_income_yoy": pct(ni, _yoy_match(s["net_income"], end)),
            "eps_yoy": pct(eps, _yoy_match(s["eps_diluted"], end)),
        })
    gaps = []
    for a, b in zip(ends, ends[1:]):
        days = (_date(a) - _date(b)).days
        if days > 100:
            x = _date(a)
            while True:
                x = quarter_end_before(x)
                if x is None or x <= _date(b):
                    break
                gaps.append(x.isoformat())
    ttm = {}
    for key in ("revenue", "net_income", "eps_diluted"):
        last4 = sorted(s[key])[-4:]
        if len(last4) == 4 and (_date(last4[-1]) - _date(last4[0])).days < 300:
            ttm[key] = sum(s[key][e] for e in last4)
    if "eps_diluted" in ttm:
        ttm["eps_diluted"] = round(ttm["eps_diluted"], 2)
    years = [{"end": e, "revenue": f["annual"]["revenue"].get(e), "net_income": f["annual"]["net_income"].get(e),
              "eps_diluted": f["annual"]["eps_diluted"].get(e)}
             for e in sorted(set(f["annual"]["revenue"]) | set(f["annual"]["net_income"]), reverse=True)[:3]]
    return {"rows": rows, "ttm": ttm, "years": years, "gaps": sorted(gaps, reverse=True),
            "currency": f.get("currency") or "INR"}


def cr(v):
    """₹ crore, Indian grouping: 1.2345e11 -> "12,345"."""
    if v is None:
        return "-"
    s = "%.0f" % abs(v / CRORE)
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ("-" if v < 0 else "") + ",".join(groups + [tail])


def changes(result):
    """Plain sentences: what changed in the latest quarter Yahoo has."""
    rows = result["rows"]
    if not rows:
        return []
    cur = rows[0]
    prev = rows[1] if len(rows) > 1 else None
    out = []
    line = "%s (quarter ending %s): revenue ₹%s cr" % (cur["fiscal"], cur["end"], cr(cur["revenue"]))
    if cur["revenue_yoy"] is not None:
        line += " (%+.1f%% vs a year earlier)" % cur["revenue_yoy"]
    line += ", net profit ₹%s cr" % cr(cur["net_income"])
    if cur["net_income_yoy"] is not None:
        line += " (%+.1f%%)" % cur["net_income_yoy"]
    if cur["eps_diluted"] is not None:
        line += ", diluted EPS ₹%.2f" % cur["eps_diluted"]
        if cur["eps_yoy"] is not None:
            line += " (%+.1f%%)" % cur["eps_yoy"]
    out.append(line + ".")
    for key, name in (("gross_margin", "Gross margin"), ("operating_margin", "Operating margin"),
                      ("net_margin", "Net margin")):
        if cur[key] is None:
            continue
        s = "%s %.1f%%" % (name, cur[key])
        if prev and prev[key] is not None:
            s += " (%+.1f points vs the quarter before)" % (cur[key] - prev[key])
        out.append(s + ".")
    if cur["revenue_yoy"] is None:
        out.append("No quarter a year earlier in Yahoo's data to compare with: read growth from the filing.")
    if cur["net_income"] is not None and cur["operating_income"] is not None \
            and cur["net_income"] > cur["operating_income"]:
        out.append("Net profit is above operating profit: it includes other income or one-off gains. Check "
                   "the filing before reading it as growth.")
    if prev and cur["revenue"] is not None and prev["revenue"]:
        out.append("Revenue %+.1f%% vs the quarter before (many businesses are seasonal: compare with a year "
                   "earlier first)." % pct(cur["revenue"], prev["revenue"]))
    return out


# ---------------------------------------------------------------- filings (same parser as trader-news)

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
        raise FactsError("the NSE announcements feed is not valid XML: %s" % exc)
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
        raise FactsError("EQUITY_L.csv is empty")
    hdr = [h.strip().upper() for h in rows[0]]
    if "SYMBOL" not in hdr or "SERIES" not in hdr:
        raise FactsError("not NSE's EQUITY_L.csv")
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


def results_score(a):
    """How surely an announcement is the results themselves: 0 = not results."""
    subj, text = a.get("subject", ""), a.get("text", "")
    hay = subj + " " + text
    if re.search(NOT_RESULTS, hay, re.I) or re.search(r"board meeting intimation|prior intimation", subj, re.I):
        return 0
    if re.search(r"integrated filing- financial|financial results updates", subj, re.I):
        return 3
    if re.search(r"outcome of board meeting", subj, re.I):
        return 3 if re.search(r"financial results?", text, re.I) else 2
    if re.search(r"financial results?", text, re.I) and re.search(r"quarter|half year|year ended", text, re.I):
        return 1
    return 0


def period_of(a):
    """The quarter end a results filing covers: from its text, else the quarter end before the filing."""
    text = a.get("text", "")
    m = re.search(r"ended\s+(?:on\s+)?([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", text) or \
        re.search(r"ended\s+(?:on\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+),?\s+(\d{4})", text)
    if m:
        a1, a2, y = m.groups()
        mon, day = (a1, a2) if not a1.isdigit() else (a2, a1)
        if mon[:3].lower() in MONTHS:
            try:
                return _dt.date(int(y), MONTHS[mon[:3].lower()], int(day)), "stated"
            except ValueError:
                pass
    if a.get("time"):
        return quarter_end_before(to_ist(a["time"]).date()), "assumed"
    return None, None


def latest_results(anns, sym):
    """The newest results day's filings for sym: (best, others)."""
    cands = [a for a in anns if a.get("symbol") == sym and a.get("time") and results_score(a) > 0]
    if not cands:
        return None, []
    day = max(to_ist(a["time"]).date() for a in cands)
    same = [a for a in cands if to_ist(a["time"]).date() == day]
    same.sort(key=lambda a: (-results_score(a), not a["link"].lower().endswith(".pdf"), a["time"]))
    return same[0], same[1:]


def next_results(anns, sym, today):
    due = [meeting_date(a) for a in anns if a.get("symbol") == sym]
    due = [d for d in due if d and d >= today]
    return min(due) if due else None


def download(fetcher, url, folder, sym):
    """Save a filing to trader/filings/<SYM>-<file>; returns the path (kept if already there)."""
    base = re.sub(r"[^A-Za-z0-9._-]", "_", url.rstrip("/").rsplit("/", 1)[-1]) or "filing"
    path = os.path.join(folder, "%s-%s" % (sym, base))
    if os.path.isfile(path):
        return path
    data = fetcher.get(url, "filing-" + base)
    os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


# ---------------------------------------------------------------- output

def _p(v):
    return "-" if v is None else "%+.1f%%" % v if v < 0 or v > 0 else "0.0%"


def _pm(v):
    return "-" if v is None else "%.1f%%" % v


def stale_note(result, filing):
    if not filing or not filing.get("period"):
        return None
    latest = result["rows"][0]["end"] if result["rows"] else None
    if latest is None or filing["period"] > latest:
        return ("Yahoo does not have the %s quarter (ending %s) yet: the numbers above stop at %s. Read the "
                "filing: %s" % (fiscal_label(filing["period"]), filing["period"],
                                latest or "nothing", filing.get("path") or filing["link"]))
    return None


def render(sym, name, result, filing, others, upcoming):
    out = ["%s (%s), NSE. ₹ crore except EPS (₹). Source: Yahoo Finance fundamentals (unofficial, can lag; "
           "consolidated or standalone not stated)." % (name or sym, sym), ""]
    out.append("%-11s %-8s %10s %8s %7s %7s %7s %10s %8s %7s" % (
        "quarter end", "fiscal", "revenue", "rev yoy", "gross", "oper", "net", "net prof", "EPS dil", "EPS yoy"))
    for r in result["rows"]:
        out.append("%-11s %-8s %10s %8s %7s %7s %7s %10s %8s %7s" % (
            r["end"], r["fiscal"], cr(r["revenue"]), _p(r["revenue_yoy"]), _pm(r["gross_margin"]),
            _pm(r["operating_margin"]), _pm(r["net_margin"]), cr(r["net_income"]),
            "-" if r["eps_diluted"] is None else "%.2f" % r["eps_diluted"], _p(r["eps_yoy"])))
    if result["gaps"]:
        out.append("Missing in Yahoo's data: %s (left blank, not filled in)." % ", ".join(
            "%s (%s)" % (fiscal_label(g), g) for g in result["gaps"]))
    t = result["ttm"]
    if t:
        out.append("")
        out.append("Last 4 quarters: revenue ₹%s cr, net profit ₹%s cr, diluted EPS %s." % (
            cr(t.get("revenue")), cr(t.get("net_income")),
            "₹%.2f" % t["eps_diluted"] if t.get("eps_diluted") is not None else "-"))
    for y in result["years"][:2]:
        out.append("Year to %s: revenue ₹%s cr, net profit ₹%s cr%s." % (
            y["end"], cr(y["revenue"]), cr(y["net_income"]),
            (", diluted EPS ₹%.2f" % y["eps_diluted"]) if y["eps_diluted"] is not None else ""))
    out.append("")
    out.append("What changed (Yahoo's latest quarter):")
    for line in changes(result):
        out.append("  - " + line)
    out.append("")
    if filing:
        out.append("Latest results filing on the NSE, %s IST: %s" % (
            to_ist(filing["time"]).strftime("%Y-%m-%d %H:%M"), filing["subject"]))
        out.append("  %s" % filing["text"][:300])
        out.append("  period: %s %s%s" % (fiscal_label(filing["period"]), filing["period"],
                                          " (assumed from the filing date)" if filing["period_how"] == "assumed"
                                          else ""))
        out.append("  %s" % (("saved to " + filing["path"]) if filing.get("path") else filing["link"]))
        for o in others[:6]:
            out.append("  same day: %s  %s" % (o["subject"], o["link"]))
    else:
        out.append("No results filing for %s in the last %d days of NSE announcements this tool has seen. "
                   "Run trader-news daily to keep the archive, or open the company's page on nseindia.com."
                   % (sym, ARCHIVE_DAYS))
    if upcoming:
        out.append("Next board meeting on results: %s." % upcoming.strftime("%a %d %b %Y"))
    note = stale_note(result, filing)
    if note:
        out.append("")
        out.append("NOTE: " + note)
    return "\n".join(out) + "\n"


def metrics_row(sym, name, result, filing):
    rows = result["rows"]
    cur = rows[0] if rows else {}
    t = result["ttm"]
    return {"symbol": sym, "name": name, "period_end": cur.get("end"), "fiscal": cur.get("fiscal"),
            "revenue_ttm_cr": round(t["revenue"] / CRORE, 2) if t.get("revenue") is not None else None,
            "net_income_ttm_cr": round(t["net_income"] / CRORE, 2) if t.get("net_income") is not None else None,
            "eps_ttm": t.get("eps_diluted"), "revenue_growth_yoy": cur.get("revenue_yoy"),
            "net_income_growth_yoy": cur.get("net_income_yoy"), "eps_growth_yoy": cur.get("eps_yoy"),
            "gross_margin": cur.get("gross_margin"), "operating_margin": cur.get("operating_margin"),
            "net_margin": cur.get("net_margin"),
            "latest_filing": filing["link"] if filing else None,
            "latest_filing_period": filing["period"] if filing else None,
            "source": "Yahoo Finance fundamentals + NSE announcements"}


# ---------------------------------------------------------------- main

def main(argv=None):
    for stream in (sys.stdout, sys.stderr):   # the rupee sign on a Windows console
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Earnings reader (trader-analyst): numbers and the latest filing.")
    ap.add_argument("symbols", nargs="+")
    ap.add_argument("--quarters", type=int, default=6)
    ap.add_argument("--metrics", metavar="FILE", help="merge one row per symbol into this JSON file")
    ap.add_argument("--archive", default="trader/state/announcements.json")
    ap.add_argument("--names", default="trader/state/equity_l.csv", help="cached NSE equity list")
    ap.add_argument("--filings", default="trader/filings", help="where filing PDFs are saved")
    ap.add_argument("--no-download", action="store_true", help="list the filing, do not save it")
    ap.add_argument("--offline", metavar="DIR")
    ap.add_argument("--now", help="pretend it is this IST time, e.g. \"2026-11-02 18:00\"")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        now = parse_now(a.now)
        today = to_ist(now).date()
        fetcher = Fetcher(offline=a.offline)
        names = load_names(fetcher, a.names, today)
        by_key = {}
        for s, n in names.items():
            by_key.setdefault(name_key(n), s)
        notes = []
        try:
            fresh = parse_announcements(fetcher.get(ANN_URL, "nse-announcements.xml"))
        except FactsError as exc:
            notes.append("NSE announcements: %s (using the archive only)" % exc)
            fresh = []
        for x in fresh:
            x["symbol"] = symbol_for(x["company"], x["link"], names, by_key)
        anns = fresh if a.offline else merge_archive(a.archive, fresh, now)
    except FactsError as exc:
        print("facts.py: %s" % exc, file=sys.stderr)
        return 1
    code, docs = 0, []
    for raw in a.symbols:
        sym = raw.upper()[:-3] if raw.upper().endswith(".NS") else raw.upper()
        try:
            result = analyse(parse_fundamentals(fetch_fundamentals(fetcher, sym, now)), a.quarters)
            best, others = latest_results(anns, sym)
            filing = None
            if best:
                period, how = period_of(best)
                filing = dict(best, period=period.isoformat() if period else None, period_how=how, path=None)
                if not a.no_download and not a.offline:
                    try:
                        filing["path"] = download(fetcher, best["link"], a.filings, sym)
                    except FactsError as exc:
                        notes.append("could not save %s: %s" % (best["link"], exc))
            upcoming = next_results(anns, sym, today)
        except FactsError as exc:
            print("facts.py: %s: %s" % (sym, exc), file=sys.stderr)
            code = 1
            continue
        name = names.get(sym)
        if a.json:
            docs.append({"symbol": sym, "name": name, "result": result,
                         "filing": dict(filing, time=filing["time"].isoformat()) if filing else None,
                         "next_results": upcoming.isoformat() if upcoming else None,
                         "note": stale_note(result, filing)})
        else:
            sys.stdout.write(render(sym, name, result, filing, others, upcoming))
            print("")
        if a.metrics:
            doc = load_json(a.metrics) or {"rows": []}
            doc["rows"] = [r for r in doc.get("rows", []) if r.get("symbol") != sym] + \
                [metrics_row(sym, name, result, filing)]
            save_json(a.metrics, doc)
    if a.json:
        print(json.dumps({"companies": docs, "notes": notes}, indent=2, ensure_ascii=False))
    else:
        for n in notes:
            print("note: " + n)
        print("Numbers only, not a recommendation. Not financial advice.")
    return code


if __name__ == "__main__":
    sys.exit(main())
