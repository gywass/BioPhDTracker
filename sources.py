"""Read public admissions data. Every reader returns plain dicts and raises SourceError on trouble."""
import csv
import datetime as dt
import html
import io
import json
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

import matching

try:
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _SSL = ssl.create_default_context()

USER_AGENT = "BioPhDTracker/2.0"
CACHE_SECONDS = 300
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}

DEFAULT_SHEETS = [
    {"name": "Bioscience PhD Admissions sheet", "id": "1SrSQfrkiQ9shXQdyS6UDlXQD52ctWOay3-PbR5phBVI",
     "tabs": ["Biosciences"], "entry_year": 2027},
    {"name": "Graduate Admissions sheet", "id": "18Ji4iQ9fx7sQy4bNB3wo8fC5VEpSu8ooLJihngiEhO4",
     "tabs": ["Biosciences", "Earth, Atmospheric & Ocean Science"], "entry_year": 2027},
]


class SourceError(Exception):
    pass


_cache, _cache_lock, _last_hit = {}, threading.Lock(), {}


def fetch(url, fresh=False):
    """GET a page. One request at a time, at most one a second per site, cached for five minutes."""
    with _cache_lock:
        hit = _cache.get(url)
        if hit and not fresh and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
        host = urllib.parse.urlsplit(url).netloc
        time.sleep(max(0, 1 - (time.time() - _last_hit.get(host, 0))))
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30, context=_SSL) as r:
                body = r.read(12_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise SourceError(f"{host} answered with error {e.code}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise SourceError(f"could not reach {host}") from e
        finally:
            _last_hit[host] = time.time()
        _cache[url] = (time.time(), body)
        return body


# ---------- dates ----------
def entry_year(d):
    """The fall a date belongs to: December 2026 and February 2027 both mean Fall 2027."""
    return d.year + 1 if d.month >= 7 else d.year


def parse_month_day(text, reference):
    """'Dec 15' seen on `reference` -> the latest Dec 15 that is not after it."""
    m = re.search(r"([A-Za-z]{3})[a-z]* (\d{1,2})", text or "")
    if not m or m.group(1).lower() not in MONTHS:
        return None
    for year in (reference.year, reference.year - 1):
        try:
            d = dt.date(year, MONTHS[m.group(1).lower()], int(m.group(2)))
        except ValueError:
            continue
        if d <= reference:
            return d
    return None


def sheet_dates(text, year):
    """'12/14, 12/16/26' -> dates in the cycle that ends in fall `year`."""
    out = []
    for mo, day in re.findall(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/\d{2,4})?(?![\d/])", text or ""):
        try:
            out.append(dt.date(year - 1 if int(mo) >= 7 else year, int(mo), int(day)))
        except ValueError:
            pass
    return sorted(out)


# ---------- GradCafe ----------
class _Rows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell, self.body, self.saw_body = [], None, None, False, False

    def handle_starttag(self, tag, attrs):
        if tag == "tbody":
            self.body = self.saw_body = True
        elif self.body and tag == "tr":
            self.row = {"cells": [], "link": ""}
        elif self.row is not None and tag == "td":
            self.cell = []
        elif self.row is not None and tag == "a":
            href = dict(attrs).get("href") or ""
            if href.startswith("/result/"):
                self.row["link"] = href

    def handle_data(self, data):
        if self.cell is not None and data.strip():
            self.cell.append(data.strip())

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            self.row["cells"].append(self.cell)
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        elif tag == "tbody":
            self.body = False


def parse_gradcafe(page):
    p = _Rows()
    p.feed(page)
    if not p.saw_body and not re.search(r"no results|0 results", page, re.I):
        raise SourceError("GradCafe's page layout was not recognised")
    posts, cur = [], None
    for row in p.rows:
        c = row["cells"]
        if len(c) >= 4:
            cur = None
            m = re.match(r"(Interview|Accepted|Rejected|Wait listed|Other) on (.+)", " ".join(c[3]))
            try:
                added = dt.datetime.strptime(" ".join(c[2]), "%b %d, %Y").date()
            except ValueError:
                continue
            d = parse_month_day(m.group(2), added) if m else None
            if not d:
                continue
            prog = c[1]
            degree = prog[-1] if len(prog) > 1 else ""
            cur = {"university": " ".join(c[0]), "program": " ".join(prog[:-1] if len(prog) > 1 else prog),
                   "degree": degree, "kind": m.group(1), "date": d.isoformat(), "entry_year": entry_year(d),
                   "origin": "", "comment": "", "link": "https://www.thegradcafe.com" + row["link"] if row["link"] else ""}
            posts.append(cur)
        elif cur is not None and c:
            words = " ".join(c[0])
            if re.search(r"\b(Fall|Spring|Summer) \d{4}\b", words) and not cur["origin"]:
                cur["origin"] = "International" if "International" in words else ("American" if "American" in words else "")
            else:
                cur["comment"] = (cur["comment"] + " " + words).strip()[:600]
    return posts


def gradcafe(university, names, fresh=False):
    queries = [f"{university} {n}" for n in names if n][:3]
    # GradCafe ranks by word overlap, so also search the school's shortest distinctive name.
    key = [w for w in re.sub(r"\(.*?\)", "", names[0]).split() if w.lower() not in matching.STOP]
    for k in sorted(matching.uni_keys(university), key=len)[:2]:
        place = [w for w in k.split() if w not in ("university", "of", "uc", "the")]
        queries.append(" ".join(place[:3] + key[:2]))
    seen, out = set(), []
    for q in dict.fromkeys(re.sub(r"\s+", " ", q) for q in queries):
        for post in parse_gradcafe(fetch("https://www.thegradcafe.com/survey?q=" + urllib.parse.quote(q), fresh)):
            ident = post["link"] or json.dumps(post, sort_keys=True)
            if ident in seen or post["degree"].lower().startswith("master"):
                continue
            if matching.same_university(university, post["university"]) and matching.same_program(names, post["program"]):
                seen.add(ident)
                out.append(post)
    return sorted(out, key=lambda p: p["date"], reverse=True)


# ---------- Google Sheets ----------
def _yes(v):
    return v.strip().lower() in ("true", "yes")


def parse_sheet(text):
    """Both applicant spreadsheets -> rows with the same field names."""
    rows = list(csv.reader(io.StringIO(text)))
    head = next((i for i, r in enumerate(rows[:10]) if r and r[0].strip().lower().startswith("university")), None)
    if head is None:
        raise SourceError("the spreadsheet's layout was not recognised")
    titles = [re.sub(r"\s+", " ", t).strip().lower() for t in rows[head]]
    find = lambda start: next((i for i, t in enumerate(titles) if t.startswith(start)), None)
    col = {"dates": find("interview dates"), "note": find("other comments") or find("notes"),
           "mode": find("in person/virtual") or find("interview method"), "who": find("citizenship") or find("domestic/"), "degree": find("degree")}
    invite = find("date of interview invite")
    wide = invite is not None
    if wide:
        col.update(out=2, offers=3, rejections=4, invite=invite, verified=14, offer=find("date of acceptance"), offer_verified=15)
    elif col["dates"]:
        col.update(out=find("interviews out"), offers=find("acceptances out"), rejections=find("rejections out"),
                   invite=col["dates"] - 1, verified=None, offer=col["mode"] + 2 if col["mode"] else None)
    else:
        raise SourceError("the spreadsheet's columns were not recognised")
    out, uni = [], ""
    for r in rows[head + 1:]:
        uni = r[0].strip() or uni
        if not uni or len(r) < 2 or not r[1].strip():
            continue
        get = lambda k: r[col[k]].strip() if col.get(k) is not None and col[k] < len(r) else ""
        out.append({"university": uni, "program": re.sub(r"\s+", " ", r[1]).strip(), "degree": get("degree"),
                    "interviews_out": _yes(get("out")), "offers_out": _yes(get("offers")),
                    "rejections_out": _yes(get("rejections")), "invite_dates": get("invite"),
                    "interview_dates": get("dates"), "mode": get("mode"), "who": get("who"),
                    "verified": _yes(get("verified")), "offer_dates": get("offer"),
                    "offer_verified": _yes(get("offer_verified")), "note": re.sub(r"\s+", " ", get("note"))[:600]})
    return out


def sheet_rows(sheet, fresh=False):
    out = []
    for tab in sheet["tabs"]:
        url = (f"https://docs.google.com/spreadsheets/d/{sheet['id']}/gviz/tq?tqx=out:csv&headers=0&sheet="
               + urllib.parse.quote(tab))
        text = fetch(url, fresh)
        if text.lstrip().startswith("<"):
            raise SourceError("the spreadsheet is not open to anyone with the link")
        out += parse_sheet(text)
    return out


def sheet_lookup(sheet, university, names, fresh=False):
    hits = [r for r in sheet_rows(sheet, fresh)
            if not r["degree"].lower().startswith("master") and matching.same_university(university, r["university"])]
    scored = [(max(matching.program_score(n, r["program"]) for n in names if n), r) for r in hits]
    scored = [s for s in scored if s[0] >= 0.75]
    if not scored:
        return None
    row = dict(max(scored, key=lambda s: s[0])[1])
    row["dates"] = [d.isoformat() for d in sheet_dates(row["invite_dates"], sheet["entry_year"])] if row["interviews_out"] else []
    row["offers"] = [d.isoformat() for d in sheet_dates(row["offer_dates"], sheet["entry_year"])] if row["offers_out"] else []
    row["entry_year"] = sheet["entry_year"]
    return row


# ---------- GradGossip (directory and program pages only; robots.txt closes /data/) ----------
def _text(fragment):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", fragment))).strip()


def parse_directory(page):
    out = []
    for li in re.findall(r'(?s)<li class="program-row".*?(?=<li class="program-row"|</main>)', page):
        slug = re.search(r'href="/programs/([a-z0-9-]+)/"', li)
        uni = re.search(r'(?s)program-row__institution[^>]*>(.*?)</span>', li)
        name = re.search(r'(?s)program-row__name[^>]*>(.*?)</span>', li)
        if slug and uni and name:
            out.append({"slug": slug.group(1), "university": _text(uni.group(1)), "program": _text(name.group(1))})
    if not out:
        raise SourceError("GradGossip's directory layout was not recognised")
    return out


def directory(fresh=False):
    return parse_directory(fetch("https://gradgossip.com/programs/", fresh))


def parse_program_page(page):
    info = {}
    m = re.search(r'deadline-box"[^>]*data-date="(\d{4}-\d\d-\d\d)"', page)
    info["deadline"] = m.group(1) if m else ""
    for key, label in (("interviews", "Interviews"), ("decisions", "Decisions"), ("good_to_know", "Good to know")):
        m = re.search(rf"(?s)<dt>\s*{label}\s*</dt>\s*<dd>(.*?)</dd>", page)
        info[key] = _text(m.group(1)) if m else ""
    m = re.search(r'<a href="(https?://[^"]+)"[^>]*>\s*Official program page', page)
    info["official_url"] = html.unescape(m.group(1)) if m else ""
    return info


def gradgossip(university, names, fresh=False):
    scored = [(max(matching.program_score(n, e["program"]) for n in names if n), e) for e in directory()
              if matching.same_university(university, e["university"])]
    scored = [s for s in scored if s[0] >= 0.75]
    if not scored:
        return None
    e = max(scored, key=lambda s: s[0])[1]
    url = f"https://gradgossip.com/programs/{e['slug']}/"
    return {**e, "url": url, **parse_program_page(fetch(url, fresh))}
