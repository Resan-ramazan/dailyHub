#!/usr/bin/env python3
"""Collect fresh job ads, pre-filter them, and do all the mechanical checks in code.

Sources: Arbeitnow API, company ATS feeds (profile/companies.json), the Arbeitsagentur
Jobbörse API and Airbus Workday. Then, so the Claude agent doesn't spend tokens on it:
  - drops ads already in Jobs/seen_jobs.json or Jobs/tracker.csv,
  - follows copies (Arbeitnow, BA) to the employer's original page and checks it is
    still open; dead ads are dropped, live originals are marked verified_original.
Writes Jobs/<date>/raw_candidates.json, which the daily Claude agent scores.
Usage: python3 fetch_jobs.py <output_dir>
"""
import base64
import csv
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREFS = json.loads((ROOT / "profile" / "preferences.json").read_text())
SEEN_FILE = ROOT / "Jobs" / "seen_jobs.json"
API = "https://www.arbeitnow.com/api/job-board-api?page={}"
NON_DE = ["london", "paris", "zürich", "zurich", "amsterdam", "utrecht", "rotterdam", "united kingdom",
          "england", "france", "switzerland", "nederland", "netherlands", "schweiz", "wien", "vienna",
          "leeds", "toulouse", "massy", "veenendaal", "alkmaar", "chur", "bern", "satigny", "schlieren",
          "rheinfelden", "erlenbach", "bremgarten", "barendrecht", "beugen", "uk", "manchester", "dundee", "edinburgh",
          "glasgow", "dublin", "ireland", "basel", "thun", "st. gallen", "geneva", "genf", "lausanne", "delft", "eindhoven",
          "brussels", "belgium", "spain", "madrid", "barcelona", "lisbon", "portugal", "warsaw", "poland", "prague",
          "italy", "milan", "stockholm", "copenhagen", "oslo", "helsinki", "usa", "united states", "canada", "india"]


def fetch(max_pages=10):
    jobs = []
    for page in range(1, max_pages + 1):
        try:
            req = urllib.request.Request(API.format(page), headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r).get("data", [])
        except Exception as e:  # network hiccup: keep what we have
            print(f"page {page} failed: {e}", file=sys.stderr)
            break
        if not data:
            break
        jobs.extend(data)
        time.sleep(1)
    return jobs


def clean(text, limit=1500):
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = re.sub(r"\s+", " ", html.unescape(text)).strip()
    return text[:limit]


ROLE_WORDS = ["engineer", "developer", "entwickler", "scientist", "analyst", "programmer", "programmierer"]
YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-|–|to|bis)?\s*\d{0,2}\s*\+?\s*(?:years|jahre|yrs)", re.I)


def min_years(text):
    """Smallest 'N years' experience requirement in the ad (None if it states none)."""
    nums = [int(m.group(1)) for m in YEARS.finditer(text or "") if 0 < int(m.group(1)) < 15]
    return min(nums) if nums else None


def relevant(job):
    title = job["title"].lower()
    loc = (job.get("location") or "").lower()
    if any(k in title for k in PREFS["exclude_keywords"]):
        return False
    if not any(k in title for k in PREFS["title_keywords"]):
        # No level word in the title (e.g. "AI Engineer"): keep it only if it is an engineering-type role
        # whose ad asks for at most 2 years of experience, so entry-level full-time jobs are not missed.
        if not any(w in title for w in ROLE_WORDS):
            return False
        years = min_years(clean(job.get("description"), 20000))
        if years is None or years > 2:
            return False
    if not any(re.search(rf"\b{re.escape(k)}", title) for k in PREFS["field_keywords"]):
        return False
    if any(re.search(rf"\b{re.escape(k)}\b", loc) for k in NON_DE):
        return False
    return True


# ---------- Company ATS feeds (profile/companies.json) ----------
# These read the company's own job system, so every URL is the live original posting.
DE_PLACES = ["germany", "deutschland", "lübeck", "luebeck", "hamburg", "kiel", "bremen", "hannover", "berlin",
             "münchen", "munich", "muenchen", "köln", "cologne", "frankfurt", "stuttgart", "düsseldorf",
             "dusseldorf", "leipzig", "dresden", "nürnberg", "nuremberg", "karlsruhe", "aachen", "potsdam",
             "bonn", "münster", "mannheim", "heidelberg", "freiburg", "jena", "parsdorf", "gilching", "dach"]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def read_greenhouse(slug):
    data = json.loads(get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"))
    for j in data.get("jobs", []):
        yield dict(title=j["title"], company=j.get("company_name") or slug, location=(j.get("location") or {}).get("name", ""),
                   url=j["absolute_url"], posted=j.get("first_published") or j.get("updated_at"), description=html.unescape(j.get("content", "")))


def read_lever(slug):
    for j in json.loads(get(f"https://api.lever.co/v0/postings/{slug}?mode=json")):
        cat = j.get("categories") or {}
        yield dict(title=j["text"], company=slug, location=" / ".join(cat.get("allLocations") or [cat.get("location", "")]),
                   url=j["hostedUrl"], posted=j.get("createdAt"), description=j.get("descriptionPlain", "") + " " + j.get("additionalPlain", ""))


def read_ashby(slug):
    data = json.loads(get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}"))
    for j in data.get("jobs", []):
        locs = [j.get("location", "")] + [s.get("location", "") for s in j.get("secondaryLocations") or []]
        addr = ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry", "")
        yield dict(title=j["title"], company=slug, location=" / ".join(filter(None, locs + [addr])) + (" (remote)" if j.get("isRemote") else ""),
                   url=j["jobUrl"], posted=j.get("publishedAt"), description=j.get("descriptionPlain") or j.get("descriptionHtml", ""))


def read_personio(slug):
    root = ET.fromstring(get(f"https://{slug}.jobs.personio.de/xml?language=en"))
    for p in root.iter("position"):
        desc = " ".join((d.findtext("value") or "") for d in p.iter("jobDescription"))
        offices = [p.findtext("office") or ""] + [o.text or "" for o in p.iter("additionalOffice")]
        yield dict(title=p.findtext("name") or "", company=p.findtext("subcompany") or slug, location=" / ".join(filter(None, offices)),
                   url=f"https://{slug}.jobs.personio.de/job/{p.findtext('id')}", posted=p.findtext("createdAt"), description=desc)


def read_recruitee(slug):
    for j in json.loads(get(f"https://{slug}.recruitee.com/api/offers/")).get("offers", []):
        yield dict(title=j["title"], company=j.get("company_name") or slug, location=j.get("location", "") + (" (remote)" if j.get("remote") else ""),
                   url=j["careers_url"], posted=j.get("published_at"), description=j.get("description", "") + " " + j.get("requirements", ""))


# Big employers (SuccessFactors, Workday, SmartRecruiters) have thousands of ads and no full feed, so these
# readers search for entry-level words. Their list pages carry no description (and often only the first of
# several locations); each job gets a "detail" function that fetch_company calls only for jobs whose title
# passes relevant(), to fill in description and all locations.
SEARCH_WORDS = ["Werkstudent", "Working Student", "Praktikum", "Internship", "Junior", "Trainee", "Absolvent", "Graduate"]
JSON_HEAD = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "Mozilla/5.0"}


def get_retry(url, tries=3):
    for i in range(tries):
        try:
            return get(url)
        except urllib.error.HTTPError:
            raise
        except Exception:  # SuccessFactors pages time out now and then
            if i == tries - 1:
                raise
            time.sleep(3)


def read_successfactors(host):
    """SAP SuccessFactors career site (e.g. jobs.adesso-group.com): HTML search pages, 25 rows each."""
    def detail(url):
        def run():
            page = get_retry(url).decode("utf-8", "ignore")
            locs = list(dict.fromkeys(re.findall(r'addressLocality" content="([^"]*)"', page)))
            desc = re.search(r'class="jobdescription"[^>]*>(.*?)</span>\s*</div>', page, re.S)
            if desc:
                text = desc.group(1)
            else:  # nested markup on some sites: take a chunk after the opening tag (clean() trims it anyway)
                start = page.find('class="jobdescription"')
                text = page[start:start + 20000].split(">", 1)[-1] if start >= 0 else ""
            out = {"description": html.unescape(text)}
            if locs:
                out["location"] = " / ".join(locs)
            return out
        return run
    jobs, rss = {}, False
    for word in SEARCH_WORDS:
        for start in range(0 if not rss else 250, 250, 25):
            page = get_retry(f"https://{host}/search/?" + urllib.parse.urlencode({"q": word, "startrow": start})).decode("utf-8", "ignore")
            for row in re.findall(r'<tr class="data-row".*?</tr>', page, re.S):
                a = re.search(r'href="((?:/[^"/]*)?/job/[^"]+)"[^>]*>(.*?)</a>', row, re.S)
                if not a:
                    continue
                url = f"https://{host}" + html.unescape(a.group(1))
                loc = re.search(r'class="jobLocation[^"]*"[^>]*>(.*?)</span>', row, re.S)
                date = re.search(r'class="jobDate[^"]*"[^>]*>(.*?)</span>', row, re.S)
                jobs.setdefault(url, dict(title=clean(a.group(2)), company=host, url=url, description="",
                                          location=clean(loc.group(1)) if loc else "", posted=clean(date.group(1)) if date else "",
                                          detail=detail(url)))
            total = re.search(r"(?:von|of) <b>(\d+)</b>", page)
            if not total or start + 25 >= int(total.group(1)):
                break
        rss = rss or not jobs
        if rss:  # some sites render the list in another layout: their RSS feed has the same ads
            feed = ET.fromstring(get_retry(f"https://{host}/services/rss/job/?" + urllib.parse.urlencode({"locale": "de_DE", "keywords": f"({word})"})))
            for item in feed.iter("item"):
                url = (item.findtext("link") or "").split("?")[0]
                title = item.findtext("title") or ""
                loc = re.search(r"\(([^()]*, DE[^()]*)\)\s*$", title)
                jobs.setdefault(url, dict(title=title[:loc.start()].strip() if loc else title, company=host, url=url,
                                          location=loc.group(1) if loc else "", posted=item.findtext("pubDate") or "",
                                          description=item.findtext("description") or "", detail=detail(url)))
    yield from (j for u, j in jobs.items() if u)


def read_workday(slug):
    """Workday job site; slug = host/tenant/site, e.g. philips.wd3.myworkdayjobs.com/philips/jobs-and-careers."""
    host, tenant, site = slug.split("/")
    api = f"https://{host}/wday/cxs/{tenant}/{site}"

    def call(path, body=None):
        req = urllib.request.Request(api + path, data=json.dumps(body).encode() if body else None, headers=JSON_HEAD)
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)

    def detail(path):
        def run():
            info = call(path).get("jobPostingInfo", {})
            if not info.get("canApply", True):
                return {"location": "closed"}  # fails in_germany, so the job is dropped
            locs = [info.get("location", "")] + list(info.get("additionalLocations") or [])
            return {"description": info.get("jobDescription", ""), "location": " / ".join(filter(None, locs)) + " Germany"
                    * ((info.get("country") or {}).get("descriptor") == "Germany"), "posted": info.get("startDate", "")}
        return run
    jobs = {}
    for word in SEARCH_WORDS:
        for offset in range(0, 100, 20):
            data = call("/jobs", {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": word})
            for j in data.get("jobPostings", []):
                path = j.get("externalPath")
                if not path:
                    continue
                jobs.setdefault(path, dict(title=j["title"], company=tenant, url=f"https://{host}/{site}{path}", description="",
                                           location=j.get("locationsText", ""), posted=j.get("postedOn", ""), detail=detail(path)))
            if offset + 20 >= data.get("total", 0):
                break
    yield from jobs.values()


def read_smartrecruiters(slug):
    """SmartRecruiters public API, German ads only."""
    def detail(ref):
        def run():
            d = json.loads(get(ref))
            sections = (d.get("jobAd") or {}).get("sections") or {}
            return {"description": " ".join((sections.get(k) or {}).get("text", "") for k in ("jobDescription", "qualifications")),
                    "url": d.get("postingUrl") or ref}
        return run
    jobs = {}
    for word in SEARCH_WORDS:
        data = json.loads(get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?" + urllib.parse.urlencode({"country": "de", "limit": 100, "q": word})))
        for p in data.get("content", []):
            loc = p.get("location") or {}
            jobs.setdefault(p["id"], dict(title=p["name"], company=(p.get("company") or {}).get("name") or slug,
                                          url=f"https://jobs.smartrecruiters.com/{slug}/{p['id']}", description="",
                                          location=(loc.get("city") or "") + ", Germany" + (" (remote)" if loc.get("remote") else ""),
                                          posted=p.get("releasedDate", ""), detail=detail(p["ref"])))
    yield from jobs.values()


READERS = {"greenhouse": read_greenhouse, "lever": read_lever, "ashby": read_ashby, "personio": read_personio, "recruitee": read_recruitee,
           "successfactors": read_successfactors, "workday": read_workday, "smartrecruiters": read_smartrecruiters}


def fetch_company(c):
    try:
        jobs = list(READERS[c["ats"]](c["slug"]))
        for j in jobs:
            fill = j.pop("detail", None)
            if fill and relevant(j):  # details only for jobs that can still make the cut (saves requests)
                try:
                    j.update(fill())
                except Exception:
                    pass
            if c.get("name"):
                j["company"] = c["name"]
        return c, jobs, None
    except Exception as e:  # one broken board never stops the run
        return c, [], e


def in_germany(loc):
    loc = loc.lower()
    return (any(p in loc for p in DE_PLACES) or loc.strip() in ("remote", "remote (remote)", "")
            or re.search(r",\s*de\b", loc) is not None)  # SuccessFactors: "Dortmund, NW, DE, 44269"


NEARBY_ONLY = {"successfactors", "workday", "smartrecruiters"}
NEARBY = ["lübeck", "luebeck", "hamburg", "kiel", "bremen", "hannover", "berlin", "remote", "home office", "homeoffice", "mobile"]


def fetch_companies(seen):
    path = ROOT / "profile" / "companies.json"
    if not path.exists():
        return []
    companies = json.loads(path.read_text()).get("companies", [])
    found, total, failed = [], 0, []
    with ThreadPoolExecutor(8) as ex:
        for c, jobs, err in ex.map(fetch_company, companies):
            if err:
                failed.append(c["slug"])
            total += len(jobs)
            for j in jobs:
                if not relevant(j) or not in_germany(j["location"]):
                    continue
                if c["ats"] in NEARBY_ONLY and not any(p in j["location"].lower() for p in NEARBY):
                    continue  # big employers post Germany-wide: keep only ads the candidate can reach
                found.append({"source": f"{c['ats']}:{c['slug']}", "id": j["url"], "title": j["title"], "company": j["company"],
                              "location": j["location"], "remote": "remote" in j["location"].lower(), "job_types": [],
                              "url": j["url"], "posted": str(j["posted"] or ""), "seen_before": j["url"] in seen,
                              "verified_original": True, "description": clean(j["description"])})
    print(f"company feeds: {len(companies) - len(failed)}/{len(companies)} boards read, {total} jobs scanned, {len(found)} relevant"
          + (f" (failed: {', '.join(failed)})" if failed else ""))
    return found


# ---------- Arbeitsagentur Jobbörse (v6 search, v4 details) ----------
BA_SEARCH = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v6/jobs?"
BA_DETAIL = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v4/jobdetails/"
BA_HEAD = {"X-API-Key": "jobboerse-jobsuche", "User-Agent": "Mozilla/5.0"}
BA_QUERIES = ["Werkstudent Informatik", "Werkstudent Softwareentwicklung", "Werkstudent KI", "Werkstudent Data",
              "Werkstudent Frontend", "Working Student", "Junior Softwareentwickler", "Praktikum Informatik"]
BA_PLACES = [("Lübeck", 30), ("Hamburg", 25), ("Kiel", 20)]


def ba_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=BA_HEAD), timeout=30) as r:
        return json.load(r)


def ba_search(q):
    was, (wo, km) = q
    url = BA_SEARCH + urllib.parse.urlencode({"was": was, "wo": wo, "umkreis": km, "veroeffentlichtseit": 14, "size": 50})
    try:
        return ba_json(url).get("ergebnisliste") or []
    except Exception:
        return []


def ba_detail(ref):
    try:
        return ba_json(BA_DETAIL + base64.b64encode(ref.encode()).decode())
    except Exception:
        return {}


def fetch_arbeitsagentur():
    queries = [(w, p) for w in PREFS.get("ba_queries", BA_QUERIES) for p in BA_PLACES]
    hits = {}
    with ThreadPoolExecutor(6) as ex:
        for res in ex.map(ba_search, queries):
            for r in res:
                lok = (r.get("stellenlokationen") or [{}])[0].get("adresse") or r.get("arbeitsort") or {}
                loc = lok.get("ort") or ""
                job = {"title": r.get("titel") or r.get("stellenangebotsTitel") or "", "location": loc, "description": ""}
                if r.get("refnr") or r.get("referenznummer"):
                    if relevant(job):
                        hits.setdefault(r.get("refnr") or r.get("referenznummer"), (r, loc))
    found = []
    with ThreadPoolExecutor(6) as ex:
        for ref, d in zip(hits, ex.map(ba_detail, hits)):
            r, loc = hits[ref]
            original = (d.get("externeURL") or d.get("allianzpartnerUrl") or "").strip()
            if original and not original.startswith("http"):
                original = "https://" + original
            if not urllib.parse.urlparse(original).path.strip("/") or "arbeitsagentur.de" in original:
                original = ""  # only a homepage (or BA itself): the agent has to find the posting
            found.append({"source": "arbeitsagentur", "id": ref, "title": d.get("stellenangebotsTitel") or r.get("titel", ""),
                          "company": d.get("firma") or r.get("firma") or r.get("arbeitgeber", ""), "location": loc, "remote": False, "job_types": [],
                          "url": original or f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}",
                          "ba_page": f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}",
                          "posted": d.get("datumErsteVeroeffentlichung") or r.get("datumErsteVeroeffentlichung", ""),
                          "description": clean(d.get("stellenangebotsBeschreibung"))})
    print(f"arbeitsagentur: {len(queries)} searches, {len(found)} relevant")
    return found


# ---------- Airbus Workday ----------
AIRBUS = "https://ag.wd3.myworkdayjobs.com/wday/cxs/ag/Airbus"


def airbus_json(path, body=None):
    req = urllib.request.Request(AIRBUS + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch_airbus():
    posts = {}
    for text in ["Working Student", "Werkstudent", "Internship", "Junior", "Graduate"]:
        try:
            for j in airbus_json("/jobs", {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": text}).get("jobPostings", []):
                loc = j.get("locationsText", "")
                if any(p in loc.lower() for p in ("hamburg", "germany", "deutschland", "bremen", "kiel", "stade", "buxtehude")) \
                        and relevant({"title": j["title"], "location": loc, "description": ""}):
                    posts.setdefault(j["externalPath"], j)
        except Exception:
            pass
    found = []
    for path, j in posts.items():
        try:
            info = airbus_json(path).get("jobPostingInfo", {})
        except Exception:
            continue
        if not info.get("canApply", True):
            continue
        found.append({"source": "workday:airbus", "id": path, "title": j["title"], "company": "Airbus", "location": j.get("locationsText", ""),
                      "remote": False, "job_types": [], "url": "https://ag.wd3.myworkdayjobs.com/en-US/Airbus" + path,
                      "posted": info.get("startDate") or j.get("postedOn", ""), "verified_original": True,
                      "description": clean(info.get("jobDescription"))})
    print(f"airbus workday: {len(found)} relevant")
    return found


# ---------- Link check: follow copies to the original and check it is still open ----------
AGGREGATORS = ["arbeitnow.", "finest-jobs", "jobvector", "stellenanzeigen.de", "kimeta", "joblift", "jooble", "talent.com", "arbeitsagentur.de", "workingstudentjobs", "mynejo", "rapidjob", "jobgether", "stepstone",
               "indeed.", "glassdoor", "linkedin.com", "xing.com", "get-in-it.de", "stellenwerk", "jobware"]
DEAD = ["no longer available", "no longer accepting", "position has been filled", "job has expired", "this job is closed",
        "nicht mehr verfügbar", "nicht mehr verfuegbar", "bereits vergeben", "nicht mehr besetzt", "stelle ist besetzt",
        "nicht mehr aktiv", "abgelaufen", "page not found", "seite nicht gefunden", "job not found", "position closed"]


def check_link(c):
    """Sets url (original), link_check = live / dead / unverified, and verified_original."""
    url = c["url"] + "/apply" if c["source"] == "arbeitnow" else c["url"]
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "de,en"})
            with urllib.request.urlopen(req, timeout=25) as r:
                final, page = r.geturl(), r.read(400000).decode("utf-8", "ignore")
            break
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:  # rate limited: wait and retry
                time.sleep(5 * (attempt + 1))
                continue
            c["link_check"] = "dead" if e.code in (404, 410) else "unverified"
            return c
        except Exception:
            c["link_check"] = "unverified"
            return c
    if "join.com/" in final:  # join.com ships every UI string (incl. "no longer available") in each page
        status = re.search(r'"status":"([A-Z_]+)"', page)
        if status and status.group(1) != "ONLINE":
            c["link_check"] = "dead"
            return c
    # Only the visible text counts: scripts and styles hold translation strings for every state.
    visible = re.sub(r"(?is)<(script|style|noscript|template)\b.*?</\1>", " ", page)
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", visible))).lower()
    words = [w for w in re.findall(r"[a-zäöüß]{5,}", c["title"].lower()) if w not in ("working", "student", "werkstudent")]
    if any(d in text for d in DEAD):
        c["link_check"] = "dead"
    elif any(a in final for a in AGGREGATORS):
        c["link_check"] = "unverified"  # still a copy: the agent must find the original
    elif words and not any(w in text for w in words):
        c["link_check"] = "unverified"  # page doesn't name the job (generic list or JS-only page)
    else:
        c.update(url=final, link_check="live", verified_original=True)
    return c


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def known_jobs():
    """URLs and company|title keys of every job already scored (seen) or prepared (tracker)."""
    urls, keys = set(json.loads(SEEN_FILE.read_text())) if SEEN_FILE.exists() else set(), set()
    tracker = ROOT / "Jobs" / "tracker.csv"
    if tracker.exists():
        for r in csv.DictReader(tracker.open()):
            urls.add(r.get("url", ""))
            keys.add(norm(r.get("company")).split(" ")[0] + "|" + norm(r.get("title"))[:40])
    return urls, keys


def main():
    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    seen, seen_keys = known_jobs()
    candidates = fetch_companies(seen)
    for source in (fetch_arbeitsagentur, fetch_airbus):
        try:
            candidates += source()
        except Exception as e:  # one source failing never stops the run
            print(f"{source.__name__} failed: {e}")
    for j in fetch():
        if not relevant(j):
            continue
        candidates.append({
            "source": "arbeitnow",
            "id": j["url"],
            "title": j["title"],
            "company": j["company_name"],
            "location": j.get("location"),
            "remote": j.get("remote"),
            "job_types": j.get("job_types"),
            "url": j["url"],
            "posted": j.get("created_at"),
            "seen_before": j["url"] in seen,
            "description": clean(j.get("description")),
        })
    unique = {}
    for c in candidates:  # the same ad can appear twice (two feeds, or twice in one feed)
        unique.setdefault(c["url"], c)
    candidates = list(unique.values())
    # Already scored or prepared on an earlier day: the agent never needs to see them again.
    fresh = [c for c in candidates if c["url"] not in seen and c.get("ba_page") not in seen
             and norm(c["company"]).split(" ")[0] + "|" + norm(c["title"])[:40] not in seen_keys]
    print(f"dedup: {len(candidates) - len(fresh)} already seen/prepared, {len(fresh)} new")
    # Follow every copy to the original page; drop the ones that are closed.
    todo = [c for c in fresh if not c.get("verified_original")]
    with ThreadPoolExecutor(3) as ex:  # Arbeitnow answers 429 to more parallel requests
        checked = list(ex.map(check_link, todo))
    dead = sum(c.get("link_check") == "dead" for c in checked)
    print(f"link check: {len(todo)} copies checked, {sum(c.get('link_check') == 'live' for c in checked)} live originals, "
          f"{dead} dead (dropped), {sum(c.get('link_check') == 'unverified' for c in checked)} unverified")
    candidates = [c for c in fresh if c.get("link_check") != "dead"]
    target = out_dir / "raw_candidates.json"
    if target.exists():  # never overwrite an earlier run of the same day
        target = out_dir / f"raw_candidates_{time.strftime('%H%M')}.json"
    target.write_text(json.dumps(candidates, ensure_ascii=False, indent=1))
    print(f"{len(candidates)} candidates -> {target}")


if __name__ == "__main__":
    main()
