"""The saved program list, refreshing it, and turning raw reports into a status."""
import datetime as dt
import json
import os
import re
import shutil
import sys
import threading
import uuid

import matching
import sources

EDITABLE = ("university", "program", "also", "notes", "my_invite", "my_offer", "my_deadline")


def default_dir():
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    elif os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "BioPhDTracker")


def carry_over(folder):
    """Version 1 was called PhD Interview Tracker. Copy its list the first time this version opens."""
    old = os.path.join(os.path.dirname(folder), "PhD Interview Tracker", "programs.json")
    new = os.path.join(folder, "programs.json")
    if os.path.exists(old) and not os.path.exists(new):
        shutil.copyfile(old, new)


def clean_date(v):
    v = (v or "").strip()
    return dt.date.fromisoformat(v).isoformat() if v else ""


# What each timeline section follows: the GradCafe result, the spreadsheet fields, the months it
# normally happens in, and the words used for it.
KINDS = {
    "invites": {"post": "Interview", "flag": "interviews_out", "dates": "dates", "verified": "verified", "mine": "my_invite",
                "season": ((11, 15), (3, 15)), "word": "invites"},
    "offers": {"post": "Accepted", "flag": "offers_out", "dates": "offers", "verified": "offer_verified", "mine": "my_offer",
               "season": ((12, 1), (4, 30)), "word": "acceptances"},
}
CHECKLIST = ("Interview offer received", "Interview completed", "Acceptance received")


def in_season(d, season):
    """Results outside the usual months are often typing mistakes or informal contact."""
    return (d.month, d.day) >= season[0] or (d.month, d.day) <= season[1]


def season_day(d):
    return (d - dt.date(sources.entry_year(d) - 1, 12, 1)).days


def nice(d):
    return f"{d:%b} {d.day}"


def project(p, today, kind):
    """This cycle's reports of one kind, and a window for them based on past cycles."""
    k, cycle = KINDS[kind], sources.entry_year(today)
    past, current, unused = [], [], []
    for post in p.get("gradcafe") or []:
        if post["kind"] != k["post"]:
            continue
        mark = {"date": post["date"], "entry_year": post["entry_year"], "kind": post["kind"], "comment": post["comment"],
                "link": post["link"], "source": "GradCafe"}
        usual = in_season(dt.date.fromisoformat(post["date"]), k["season"]) and not re.search(
            r"ignore\s+(the\s+)?status|status here", post["comment"], re.I)
        (unused if not usual or post["entry_year"] > cycle else current if post["entry_year"] == cycle else past).append(mark)
    verified, undated = False, False
    for name, row in (p.get("sheets") or {}).items():
        if not row or row["entry_year"] != cycle or not row.get(k["flag"]):
            continue
        dates = row.get(k["dates"]) or []
        verified |= bool(row.get(k["verified"]))
        undated |= not dates
        current += [{"date": d, "entry_year": cycle, "kind": k["post"], "comment": row["note"], "link": "", "source": name} for d in dates]
    if p.get(k["mine"]):
        current.append({"date": p[k["mine"]], "entry_year": cycle, "kind": k["post"], "comment": "", "link": "", "source": "Entered by you"})

    # Programs change their schedules, so reports older than six cycles count only when nothing newer exists.
    years = sorted({m["entry_year"] for m in past}, reverse=True)
    stale = bool(years) and years[0] < cycle - 6
    years = [y for y in years if stale or y >= cycle - 6][:5]
    days = sorted(season_day(dt.date.fromisoformat(m["date"])) for m in past if m["entry_year"] in years)
    window, confidence = None, "None"
    if days:
        lo, hi = days[0], days[-1]
        if hi - lo < 6:  # a lone date is not a forecast; allow a few days either side
            lo, hi = lo - 3, hi + 3
        start = dt.date(cycle - 1, 12, 1)
        window = [(start + dt.timedelta(lo)).isoformat(), (start + dt.timedelta(hi)).isoformat()]
        confidence = "Low" if stale else "High" if len(years) >= 3 and hi - lo <= 21 else "Medium" if len(years) >= 2 else "Low"
    word, out = k["word"], bool(current) or undated
    if out:
        dates = sorted(m["date"] for m in current)
        status = f"{word.capitalize()} out: first reported {nice(dt.date.fromisoformat(dates[0]))}" if dates else f"{word.capitalize()} out (no date given)"
        expected = "Arriving now"
    elif window:
        a, b = (dt.date.fromisoformat(x) for x in window)
        expected = f"{nice(a)} – {nice(b)}"
        status = (f"No {word} reported; later than past cycles" if today > b else
                  f"No {word} reported; inside the usual window" if today >= a else f"No {word} reported yet")
    else:
        expected, status = "No past dates found", f"No {word} reported yet"
    return {"out": out, "verified": verified, "status": status, "expected": expected, "window": window, "confidence": confidence,
            "cycles_used": years, "past": past, "current": current, "unused": unused, "past_count": len(days)}


def analyse(p, today):
    cycle = sources.entry_year(today)
    others = [{"date": x["date"], "entry_year": x["entry_year"], "kind": x["kind"], "comment": x["comment"], "link": x["link"], "source": "GradCafe"}
              for x in p.get("gradcafe") or [] if x["kind"] in ("Rejected", "Wait listed")]
    info = []
    for name, row in (p.get("sheets") or {}).items():
        if row and row["entry_year"] == cycle and row["interviews_out"]:
            bits = [b for b in (row["interview_dates"], row["mode"], row["who"]) if b]
            if bits:
                info.append(f"{', '.join(bits)} ({name})")
    rejected = [m for m in others if m["kind"] == "Rejected" and m["entry_year"] < cycle]
    recent = sorted({m["entry_year"] for m in rejected}, reverse=True)[:5]
    rej = sorted((dt.date.fromisoformat(m["date"]) for m in rejected if m["entry_year"] in recent), key=season_day)
    return {"cycle": cycle, "invites": project(p, today, "invites"), "offers": project(p, today, "offers"), "others": others,
            "interview_info": info, "deadline": p.get("my_deadline") or (p.get("gradgossip") or {}).get("deadline", ""),
            "rejections": "" if not rej else nice(rej[0]) if rej[0] == rej[-1] else f"{nice(rej[0])} – {nice(rej[-1])}",
            "rejection_count": len(rej)}


def listed(programs, university, program):
    return next((p for p in programs if matching.same_university(p["university"], university)
                 and matching.program_score(p["program"], program) == 1), None)


class Tracker:
    def __init__(self, folder=None):
        self.folder = folder or default_dir()
        os.makedirs(self.folder, exist_ok=True)
        if not folder:
            carry_over(self.folder)
        self.path = os.path.join(self.folder, "programs.json")
        self.lock = threading.RLock()
        self.busy = None
        self.removed = None
        self.warning = ""
        self.waiting = []  # programs still to look up
        self.data = {"version": 2, "programs": [], "checklist": [], "sheets": [dict(s) for s in sources.DEFAULT_SHEETS]}
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    loaded = json.load(f)
                if not isinstance(loaded.get("programs"), list):
                    raise ValueError("no program list")
                self.data.update(loaded)
                if loaded.get("version", 1) < 2:  # before version 2, "Your Programs" was not linked to the charts
                    self.data["version"] = 2
                    for c in self.data["checklist"]:
                        self._chart(c["university"], c["program"])
                    self.save()
            except (ValueError, AttributeError):
                keep = self.path + f".damaged-{dt.datetime.now():%Y%m%d-%H%M%S}"
                os.replace(self.path, keep)
                self.warning = f"Your saved list could not be read, so it was set aside as {os.path.basename(keep)}."

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    def find(self, pid):
        p = next((p for p in self.data["programs"] if p["id"] == pid), None)
        if not p:
            raise ValueError("That program is no longer in your list.")
        return p

    def state(self, today=None):
        today = today or dt.date.today()
        with self.lock:
            programs = [{**p, "analysis": analyse(p, today)} for p in self.data["programs"]]
            return json.loads(json.dumps({"today": today.isoformat(), "cycle": sources.entry_year(today), "programs": programs, "checklist": self.data["checklist"],
                                          "sheets": self.data["sheets"], "busy": self.busy, "warning": self.warning,
                                          "undo": self.removed and self.removed[0]}))

    def add(self, university, program, also=None, notes="", kind=None):
        university, program = (re.sub(r"\s+", " ", str(x or "")).strip()[:200] for x in (university, program))
        if not university or not program:
            raise ValueError("Enter both a university and a program.")
        with self.lock:
            p = listed(self.data["programs"], university, program)
            if p and kind in p.get("off", []):  # taken off this chart earlier: put it back
                p["off"].remove(kind)
                self.save()
                return p["id"]
            if p:
                raise ValueError(f"{p['university']} – {p['program']} is already in your list.")
            p = {"id": uuid.uuid4().hex, "university": university, "program": program, "also": also or [], "notes": notes,
                 "my_invite": "", "my_offer": "", "my_deadline": "", "gradcafe": [], "sheets": {}, "gradgossip": None, "checked": {}, "errors": {}}
            self.data["programs"].append(p)
            self.save()
            return p["id"]

    def _chart(self, university, program):
        """Make sure a program is on both charts, and return its id there."""
        p = listed(self.data["programs"], university, program)
        if not p:
            return self.add(university, program)
        if p.pop("off", None):
            self.save()
        return p["id"]

    def remove(self, pid, kind=None):
        """Take a program off one chart, or off both when no kind is given."""
        with self.lock:
            p = self.find(pid)
            self._removed(p["program"], [self._off(p, kind)])

    def clear(self, section):
        """Empty one section. The other sections keep their programs."""
        with self.lock:
            if section == "checklist":
                steps = [self._pull(self.data["checklist"], c) for c in list(self.data["checklist"])]
            elif section in KINDS:
                steps = [self._off(p, section) for p in list(self.data["programs"]) if section not in p.get("off", [])]
            else:
                raise ValueError("That section can't be cleared.")
            self._removed("all", steps)

    def _off(self, p, kind):
        off = p.get("off", [])
        if kind is None or set(off) | {kind} >= set(KINDS):  # on no chart any more
            return self._pull(self.data["programs"], p)
        p["off"] = off + [kind]
        return lambda: p.update(off=off)

    @staticmethod
    def _pull(where, thing):
        i = where.index(thing)
        del where[i]
        return lambda: where.insert(i, thing)

    def _removed(self, name, steps):
        """Remember how to put things back, then save."""
        self.removed = (name, steps)
        self.save()

    # ---------- checklist ----------
    def _entry(self, cid):
        c = next((c for c in self.data["checklist"] if c["id"] == cid), None)
        if not c:
            raise ValueError("That program is no longer in Your Programs.")
        return c

    def check_add(self, university, program, chart=True):
        university, program = (re.sub(r"\s+", " ", str(x or "")).strip()[:200] for x in (university, program))
        if not university or not program:
            raise ValueError("Enter both a university and a program.")
        with self.lock:
            if listed(self.data["checklist"], university, program):
                raise ValueError(f"{university} – {program} is already in Your Programs.")
            self.data["checklist"].append({"id": uuid.uuid4().hex, "university": university, "program": program,
                                           "items": [{"id": uuid.uuid4().hex, "label": t, "done": False, "date": ""} for t in CHECKLIST]})
            self.save()
            return self._chart(university, program) if chart else None

    def check_remove(self, cid):
        with self.lock:
            c = self._entry(cid)
            self._removed(c["program"], [self._pull(self.data["checklist"], c)])

    def item_add(self, cid, label):
        label = re.sub(r"\s+", " ", str(label or "")).strip()[:200]
        if not label:
            raise ValueError("Type what you want to check off.")
        with self.lock:
            self._entry(cid)["items"].append({"id": uuid.uuid4().hex, "label": label, "done": False, "date": ""})
            self.save()

    def item_edit(self, cid, iid, done=None, date=None, remove=False):
        with self.lock:
            items = self._entry(cid)["items"]
            item = next((i for i in items if i["id"] == iid), None)
            if not item:
                raise ValueError("That item is no longer in Your Programs.")
            if remove:
                return self._removed(item["label"], [self._pull(items, item)])
            if done is not None:
                item["done"] = bool(done)
                item["date"] = (item["date"] or dt.date.today().isoformat()) if done else ""
            if date is not None:
                try:
                    item["date"] = clean_date(date)
                except ValueError:
                    raise ValueError("Dates need the form YYYY-MM-DD.") from None
            self.save()

    def undo(self):
        with self.lock:
            if not self.removed:
                raise ValueError("Nothing to undo.")
            for put_back in reversed(self.removed[1]):
                put_back()
            self.removed = None
            self.save()

    def edit(self, pid, changes):
        with self.lock:
            p = self.find(pid)
            new = {k: changes[k] for k in EDITABLE if k in changes}
            for k in ("my_invite", "my_offer", "my_deadline"):
                if k in new:
                    try:
                        new[k] = clean_date(new[k])
                    except ValueError:
                        raise ValueError("Dates need the form YYYY-MM-DD.") from None
            for k in ("university", "program"):
                if k in new:
                    new[k] = re.sub(r"\s+", " ", str(new[k])).strip()[:200]
                    if not new[k]:
                        raise ValueError("Enter both a university and a program.")
            if "also" in new:
                new["also"] = [str(a).strip()[:200] for a in new["also"] if str(a).strip()][:5]
            if "notes" in new:
                new["notes"] = str(new["notes"])[:5000]
            renamed = any(k in new and new[k] != p[k] for k in ("university", "program", "also"))
            p.update(new)
            if renamed:  # old reports may belong to a different program
                p.update(gradcafe=[], sheets={}, gradgossip=None, checked={}, errors={})
            self.save()
            return renamed

    def set_sheets(self, sheets):
        clean = []
        for s in sheets[:10]:
            m = re.search(r"/d/([\w-]{20,})", s.get("link", "")) or re.fullmatch(r"([\w-]{20,})", s.get("link", "").strip())
            if not m:
                raise ValueError("Paste the full Google Sheets link for each spreadsheet.")
            tabs = [t.strip() for t in s.get("tabs", "").split(";") if t.strip()]
            name = str(s.get("name", "")).strip()[:80] or "Spreadsheet"
            if not tabs or any(c["name"] == name for c in clean):
                raise ValueError("Each spreadsheet needs its own name and at least one tab name.")
            try:
                year = int(s.get("entry_year"))
            except (TypeError, ValueError):
                raise ValueError("The entry year must be a number such as 2027.") from None
            clean.append({"name": name, "id": m.group(1), "tabs": tabs, "entry_year": year})
        with self.lock:
            self.data["sheets"] = clean
            for p in self.data["programs"]:
                p["sheets"] = {k: v for k, v in p["sheets"].items() if any(c["name"] == k for c in clean)}
            self.save()

    # ---------- refresh ----------
    def refresh(self, pid=None):
        """Start a refresh in the background. One runs at a time."""
        with self.lock:
            if self.busy:
                raise ValueError("A refresh is already running.")
            ids = [self.find(pid)["id"]] if pid else [p["id"] for p in self.data["programs"]]
            if not ids:
                return None
            return self._start(ids)

    def look_up(self, *ids):
        """Refresh these programs now, or right after the refresh that is already running."""
        with self.lock:
            ids = [i for i in ids if i not in self.waiting]
            if not ids:
                return None
            if self.busy:
                self.waiting += ids
                self.busy["total"] += len(ids)
                return None
            return self._start(ids)

    def unchecked(self):
        with self.lock:
            return [p["id"] for p in self.data["programs"] if not p["checked"] and not p["errors"]]

    def _start(self, ids):
        self.waiting = list(ids)
        self.busy = {"done": 0, "total": len(ids), "name": ""}
        t = threading.Thread(target=self._refresh, daemon=True)
        t.start()
        return t

    def _refresh(self):
        n = -1
        try:
            while True:
                n += 1
                with self.lock:
                    if not self.waiting:
                        self.busy = None
                        return
                    pid = self.waiting.pop(0)
                    self.busy["done"] = n
                    try:
                        p = json.loads(json.dumps(self.find(pid)))
                    except ValueError:
                        continue  # removed while waiting
                    sheets = [dict(s) for s in self.data["sheets"]]
                    self.busy["name"] = f"{p['university']} – {p['program']}"
                self._refresh_one(p, sheets, fresh_sheets=n == 0)
        except BaseException:
            with self.lock:
                self.busy, self.waiting = None, []
            raise

    def _refresh_one(self, p, sheets, fresh_sheets):
        names = [p["program"]] + p["also"]
        jobs = [("GradCafe", lambda: sources.gradcafe(p["university"], names, True)),
                ("GradGossip", lambda: sources.gradgossip(p["university"], names, True))]
        jobs += [(s["name"], lambda s=s: sources.sheet_lookup(s, p["university"], names, fresh_sheets)) for s in sheets]
        got, errors = {}, {}
        for name, job in jobs:
            try:
                got[name] = job()
            except sources.SourceError as e:
                errors[name] = str(e)
            except Exception as e:  # an unexpected page must not stop the other sources
                errors[name] = f"unexpected problem ({type(e).__name__})"
        now = dt.datetime.now().isoformat(timespec="minutes")
        with self.lock:
            try:
                live = self.find(p["id"])
            except ValueError:
                return
            if [live["university"], live["program"], live["also"]] != [p["university"], p["program"], p["also"]]:
                return  # renamed meanwhile: these results are for the old name
            if "GradCafe" in got:  # a search shows only the newest posts, so keep older ones already seen
                merged = {x["link"] or json.dumps(x, sort_keys=True): x for x in live["gradcafe"] + got["GradCafe"]}
                live["gradcafe"] = sorted(merged.values(), key=lambda x: x["date"], reverse=True)
            if "GradGossip" in got:
                live["gradgossip"] = got["GradGossip"]
            for s in sheets:
                if s["name"] in got:
                    live["sheets"][s["name"]] = got[s["name"]]
            live["errors"] = errors  # what failed keeps its earlier data and its earlier check time
            live["checked"].update({name: now for name in got})
            self.save()

    def catalog(self):
        """Every program the sources name, for the search box."""
        entries, errors, seen = [], [], set()

        def put(u, name):
            name = re.sub(r"\s*\(?\bPhD\b\)?\s*$", "", name).strip()
            keys = matching.uni_keys(u)
            ident = (min(keys, key=len) if keys else u, tuple(sorted(matching.program_tokens(re.sub(r"\(.*?\)", "", name)))) or name)
            if name and ident not in seen and not re.search(r"\bmaster'?s?\b", name, re.I):
                seen.add(ident)
                entries.append({"university": u, "program": name})
        try:
            for e in sources.directory():
                put(e["university"], e["program"])
        except sources.SourceError as e:
            errors.append(f"GradGossip: {e}")
        for s in self.data["sheets"]:
            try:
                for r in sources.sheet_rows(s):
                    if not r["degree"].lower().startswith("master") and len(r["program"]) < 120:
                        put(r["university"], r["program"])
            except sources.SourceError as e:
                errors.append(f"{s['name']}: {e}")
        entries.sort(key=lambda e: (e["university"].lower(), e["program"].lower()))
        return {"entries": entries, "errors": errors}


NOTE = "If you aren't interviewed (researched Dec 18, 2026): "
EXAMPLES = [
    ("UCLA", "Bioinformatics", [], "rejection is very likely. Offers are generally based on the interview, though a few people were waitlisted."),
    ("UC Berkeley", "Integrative Biology", [], "rejection isn't automatic. The program's FAQ says no invitation does not mean you aren't being considered."),
    ("University of Chicago", "Committee on Evolutionary Biology", [], "rejection is likely, but the division's FAQ says you are under consideration until you get a decision."),
    ("Princeton University", "Ecology and Evolutionary Biology", [], "rejection is very likely. A professor's page says the faculty interview a short list, then choose whom to admit."),
    ("Cornell University", "Computational Biology", [], "rejection is likely. Selected applicants are interviewed; no official page says what happens to the rest."),
    ("Harvard University", "Organismic and Evolutionary Biology", [], "rejection is very likely. An invitation-only interview event comes before final decisions."),
    ("University of Chicago", "Geophysical Sciences", [], "interviews aren't a known step. Official pages don't mention them."),
    ("Colorado State University", "Biological Science", [], "no interview step is described. You need a faculty sponsor instead."),
]
