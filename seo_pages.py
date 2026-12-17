#!/usr/bin/env python3
"""YupHired SEO: static, crawlable landing pages (one per state/DC/territory and per job
type), hub pages, sitemap data and IndexNow pings.

Run by docker-entrypoint.sh at startup and after every refresh_jobs.py run:
    python3 seo_pages.py            # generate pages, update state, ping IndexNow for changed URLs
    SEO_PING=0 python3 seo_pages.py # generate only (tests/local)

Pages are written under the nginx web root:
    /jobs-in/<place>/        56 places (50 states, DC, PR, GU, VI, AS, MP) + /jobs-in/ hub
    /job-types/<type>/       job-type pages (remote, government, healthcare, ...) + /job-types/ hub

A page is indexable only when it has real jobs (places: at least one on-site job in that
place; job types: at least MIN_TYPE_JOBS). Otherwise it is written with noindex,follow and
left out of sitemap.xml.

JobPosting structured data is NEVER written here. It is only on pages for single jobs
posted directly on YupHired (employers.job_page). See SOURCES.md for the aggregated-listing decision.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from typing import Any

from cities import CITIES, MIN_CITY_JOBS, city_of, city_path

SITE = "https://yuphired.com"
HOST = "yuphired.com"
INDEXNOW_KEY = "178ed3fd3b025a399985bd91269bbf93"
OG_IMAGE = SITE + "/og-image.png?v=20261130-1608"
MIN_TYPE_JOBS = 3      # job-type pages with fewer jobs are noindex
MIN_PLACE_JOBS = 1     # place pages with fewer on-site jobs are noindex
MAX_LIST = 100
CSS_V = "20261207-2345"
CTA_LIST = "Click here to see today's openings."
BTN_LIST = "Click here to see today's openings"

# ---------------------------------------------------------------- places
# code: (name, slug, capital, region)
PLACES: dict[str, tuple[str, str, str, str]] = {
    "AL": ("Alabama", "alabama", "Montgomery", "South"), "AK": ("Alaska", "alaska", "Juneau", "West"),
    "AZ": ("Arizona", "arizona", "Phoenix", "West"), "AR": ("Arkansas", "arkansas", "Little Rock", "South"),
    "CA": ("California", "california", "Sacramento", "West"), "CO": ("Colorado", "colorado", "Denver", "West"),
    "CT": ("Connecticut", "connecticut", "Hartford", "Northeast"), "DE": ("Delaware", "delaware", "Dover", "South"),
    "DC": ("Washington, DC", "washington-dc", "Washington", "South"), "FL": ("Florida", "florida", "Tallahassee", "South"),
    "GA": ("Georgia", "georgia", "Atlanta", "South"), "HI": ("Hawaii", "hawaii", "Honolulu", "West"),
    "ID": ("Idaho", "idaho", "Boise", "West"), "IL": ("Illinois", "illinois", "Springfield", "Midwest"),
    "IN": ("Indiana", "indiana", "Indianapolis", "Midwest"), "IA": ("Iowa", "iowa", "Des Moines", "Midwest"),
    "KS": ("Kansas", "kansas", "Topeka", "Midwest"), "KY": ("Kentucky", "kentucky", "Frankfort", "South"),
    "LA": ("Louisiana", "louisiana", "Baton Rouge", "South"), "ME": ("Maine", "maine", "Augusta", "Northeast"),
    "MD": ("Maryland", "maryland", "Annapolis", "South"), "MA": ("Massachusetts", "massachusetts", "Boston", "Northeast"),
    "MI": ("Michigan", "michigan", "Lansing", "Midwest"), "MN": ("Minnesota", "minnesota", "Saint Paul", "Midwest"),
    "MS": ("Mississippi", "mississippi", "Jackson", "South"), "MO": ("Missouri", "missouri", "Jefferson City", "Midwest"),
    "MT": ("Montana", "montana", "Helena", "West"), "NE": ("Nebraska", "nebraska", "Lincoln", "Midwest"),
    "NV": ("Nevada", "nevada", "Carson City", "West"), "NH": ("New Hampshire", "new-hampshire", "Concord", "Northeast"),
    "NJ": ("New Jersey", "new-jersey", "Trenton", "Northeast"), "NM": ("New Mexico", "new-mexico", "Santa Fe", "West"),
    "NY": ("New York", "new-york", "Albany", "Northeast"), "NC": ("North Carolina", "north-carolina", "Raleigh", "South"),
    "ND": ("North Dakota", "north-dakota", "Bismarck", "Midwest"), "OH": ("Ohio", "ohio", "Columbus", "Midwest"),
    "OK": ("Oklahoma", "oklahoma", "Oklahoma City", "South"), "OR": ("Oregon", "oregon", "Salem", "West"),
    "PA": ("Pennsylvania", "pennsylvania", "Harrisburg", "Northeast"), "RI": ("Rhode Island", "rhode-island", "Providence", "Northeast"),
    "SC": ("South Carolina", "south-carolina", "Columbia", "South"), "SD": ("South Dakota", "south-dakota", "Pierre", "Midwest"),
    "TN": ("Tennessee", "tennessee", "Nashville", "South"), "TX": ("Texas", "texas", "Austin", "South"),
    "UT": ("Utah", "utah", "Salt Lake City", "West"), "VT": ("Vermont", "vermont", "Montpelier", "Northeast"),
    "VA": ("Virginia", "virginia", "Richmond", "South"), "WA": ("Washington", "washington", "Olympia", "West"),
    "WV": ("West Virginia", "west-virginia", "Charleston", "South"), "WI": ("Wisconsin", "wisconsin", "Madison", "Midwest"),
    "WY": ("Wyoming", "wyoming", "Cheyenne", "West"),
    "PR": ("Puerto Rico", "puerto-rico", "San Juan", "territory"), "GU": ("Guam", "guam", "Hagåtña", "territory"),
    "VI": ("U.S. Virgin Islands", "us-virgin-islands", "Charlotte Amalie", "territory"),
    "AS": ("American Samoa", "american-samoa", "Pago Pago", "territory"),
    "MP": ("Northern Mariana Islands", "northern-mariana-islands", "Saipan", "territory"),
}
PLACE_BY_SLUG = {v[1]: k for k, v in PLACES.items()}

# ---------------------------------------------------------------- job types
# slug: (label, regex on title+category or special key, definition sentence)
TYPES: dict[str, tuple[str, str, str]] = {
    "remote": ("Remote", "@remote",
               "Remote jobs you can do from home anywhere in the United States, from software and support to sales and writing."),
    "government": ("Government & Federal", "@government",
                   "Federal, city and public-sector jobs with pay listed on the posting, from agencies hiring in every state and territory."),
    # The rest are primary types: each job gets the FIRST one whose pattern matches its title (order matters).
    "healthcare": ("Healthcare", r"nurs|physician|medical|psycholog|therap|pharmac|dental|clinic|\bhealth\b|paramedic|caregiver|patient|surgeon|radiolog|veterinar|dermatolog|hospital|mental health|behavioral",
                   "Nursing, clinical, behavioral-health and other medical jobs, including roles with federal health systems."),
    "software-it": ("Software & IT", r"software|developer|programm|devops|full.?stack|front.?end|back.?end|\bcloud\b|cyber|information technology|\bit\b|\bai\b|machine learning|data engineer|\bnetwork|\bweb\b|\bux\b|\bapi\b|database|information security|systems? (administrator|engineer|analyst)|sre\b|\bqa\b",
                    "Software engineering, IT support, cloud, security and data-platform jobs."),
    "data-analytics": ("Data & Analytics", r"data|scientist|analytic|statistic|intelligence|research",
                       "Data science, analytics and research jobs for people who work with numbers and evidence."),
    "customer-support": ("Customer Support", r"customer|help ?desk|support (specialist|representative|agent|engineer)|service representative|client success|contact center|call center",
                         "Customer service, technical support and customer success jobs."),
    "sales-marketing": ("Sales & Marketing", r"sales|marketing|business development|account (executive|manager)|advertis|brand|\bppc\b|\bseo\b|content|growth|partnerships",
                        "Sales, business development, marketing and content jobs."),
    "finance-accounting": ("Finance & Accounting", r"financ|accountant|accounting|audit|budget|payroll|bookkeep|treasury|\btax\b|procurement|contracting|credit|loan|actuar|controller|grants",
                           "Finance, accounting, audit, budget and procurement jobs."),
    "security-legal": ("Security & Legal", r"attorney|legal|paralegal|police|security|investigat|correction|law enforcement|compliance|inspector|\bguard\b|counsel",
                       "Security, law-enforcement, legal and compliance jobs."),
    "engineering": ("Engineering", r"engineer|architect|surveyor",
                    "Engineering and architecture jobs across civil, mechanical, electrical and systems work."),
    "trades-maintenance": ("Trades & Maintenance", r"mechanic|maintenance|electrician|plumb|operator|technician|aircraft|custodial|carpent|weld|repair|facility|laborer|janitor",
                           "Skilled-trades, mechanic, technician, facilities and maintenance jobs."),
    "education-social-services": ("Education & Social Services", r"instructor|teacher|education|training|trainer|social work|community|counselor|student|tutor|peer support|veterans service",
                                  "Teaching, training, social-work and community-program jobs."),
    "operations-logistics": ("Operations & Logistics", r"supply|logistic|operations|transportation|warehouse|driver|shipping|inventory|dispatch",
                             "Operations, supply-chain, transportation and warehouse jobs."),
    "admin-office": ("Administrative & Office", r"administrative|assistant|secretary|clerk|office|coordinator|receptionist|human resources|\bhr\b|recruit|talent",
                     "Administrative, office-support, HR and coordination jobs."),
    "management": ("Management & Leadership", r"manager|director|supervis|chief|executive|\blead\b|head of|vice president|\bvp\b|program",
                   "Manager, director and team-lead jobs."),
}
SPECIAL = ("remote", "government")

# Static pages that are indexable (index,follow). Tracked by content hash so sitemap lastmod is the date the
# page last actually changed, and so IndexNow gets a ping when a deploy changes one.
STATIC_PAGES = ["", "founding-employers.html", "employer.html", "guarantee.html", "employer-benefits.html",
                "about.html", "no-ghosting.html", "creator.html"]

SOURCE_LABEL = {"usajobs": "USAJOBS", "himalayas": "Himalayas", "jobicy": "Jobicy", "remoteok": "Remote OK",
                "nycjobs": "NYC Jobs", "remotive": "Remotive", "jooble": "Jooble", "yuphired": "YupHired"}
GOV_SOURCES = {"usajobs", "nycjobs"}


# ---------------------------------------------------------------- helpers
def site_root() -> str:
    return (os.environ.get("SERVE_STATIC") or "/usr/share/nginx/html").rstrip("/")


def state_path() -> str:
    p = os.environ.get("SEO_STATE_PATH")
    if p:
        return p
    return "/data/seo_state.json" if os.path.isdir("/data") else os.path.join(site_root(), ".seo_state.json")


def log(msg: str) -> None:
    print("[seo] " + msg, flush=True)


esc = html.escape


def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def parse_ts(s: Any) -> float:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def place_path(code: str) -> str:
    return "/jobs-in/%s/" % PLACES[code][1]


def type_path(slug: str) -> str:
    return "/job-types/%s/" % slug


def plural(n: int, one: str, many: str | None = None) -> str:
    return "%d %s" % (n, one if n == 1 else (many or one + "s"))


def fit(options: list[str], limit: int) -> str:
    for o in options:
        if len(o) <= limit:
            return o
    return options[-1][:limit].rstrip()


def compile_types() -> dict[str, re.Pattern]:
    return {s: re.compile(v[1], re.I) for s, v in TYPES.items() if not v[1].startswith("@")}


def primary_type(job: dict[str, Any], rx: dict[str, re.Pattern]) -> str:
    """The first primary job type whose pattern matches the job title (or '' if none)."""
    blob = str(job.get("title") or "").lower()
    for s in TYPES:
        if s in rx and rx[s].search(blob):
            return s
    return ""


def type_matches(slug: str, job: dict[str, Any], rx: dict[str, re.Pattern]) -> bool:
    kind = TYPES[slug][1]
    if kind == "@remote":
        return bool(job.get("is_remote"))
    if kind == "@government":
        return job.get("source") in GOV_SOURCES
    return primary_type(job, rx) == slug


def job_types(job: dict[str, Any], rx: dict[str, re.Pattern]) -> list[str]:
    return [s for s in TYPES if type_matches(s, job, rx)]


ANNUAL = re.compile(r"\$([\d,]+(?:\.\d+)?)\s*(?:[–-]\s*\$?([\d,]+(?:\.\d+)?))?\s*(?:/yr|per year|a year|/year)?", re.I)


def annual_range(job: dict[str, Any]) -> tuple[float, float] | None:
    t = str(job.get("salary_text") or "")
    if not job.get("pay_listed", True) or "/hr" in t or "hour" in t.lower() or "month" in t.lower():
        return None
    m = ANNUAL.search(t)
    if not m:
        return None
    try:
        lo = float(m.group(1).replace(",", ""))
        hi = float(m.group(2).replace(",", "")) if m.group(2) else lo
    except ValueError:
        return None
    if lo < 15000 or hi > 2_000_000:
        return None
    return lo, hi


def money(v: float) -> str:
    return "$" + format(int(round(v)), ",")


def median(vals: list[float]) -> float:
    v = sorted(vals)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def city_label(job: dict[str, Any]) -> str:
    """Display city for an on-site job (target cities by name; otherwise the text before the state)."""
    slug = city_of(job)
    if slug:
        return CITIES[slug]["name"]
    parts = [p.strip() for p in str(job.get("location") or "").split(",") if p.strip()]
    if len(parts) >= 2:
        c = parts[-2]
        return c if len(c) <= 28 else ""
    return ""


def top_counts(items: list[str], n: int) -> list[tuple[str, int]]:
    cnt: dict[str, int] = {}
    for it in items:
        if it:
            cnt[it] = cnt.get(it, 0) + 1
    return sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def join_and(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def pay_sentence(jobs: list[dict[str, Any]], where: str) -> str:
    ranges = [r for r in (annual_range(j) for j in jobs) if r]
    listed = sum(1 for j in jobs if j.get("pay_listed", True))
    out = ""
    if ranges:
        lo, hi = min(r[0] for r in ranges), max(r[1] for r in ranges)
        mid = median([(r[0] + r[1]) / 2 for r in ranges])
        out = "Where annual pay is listed, advertised salaries %s run from %s to %s a year (typical midpoint %s) across %s." % (
            where, money(lo), money(hi), money(mid), plural(len(ranges), "listing"))
    if jobs and listed:
        out += (" " if out else "") + "%d of %d listings here show pay." % (listed, len(jobs))
    return out


# Short, factual context for the places we are building out first.
STATE_NOTES = {
    "NY": "Most New York listings are in New York City, where city agencies post through NYC Jobs; upstate, federal and regional employers hire in places like Albany, Rochester and Syracuse.",
    "KY": "Kentucky hiring centers on Louisville and Lexington, with large federal employers at Fort Campbell and Fort Knox.",
    "AL": "Alabama's biggest hiring hubs are Huntsville, Birmingham and Montgomery, with federal employers including Redstone Arsenal and Maxwell Air Force Base.",
    "PA": "Pennsylvania jobs cluster around Philadelphia and Pittsburgh, with federal and military employers in central Pennsylvania such as Mechanicsburg.",
    "NJ": "New Jersey sits between New York City and Philadelphia, so many jobs here are a commute from either; federal employers include Joint Base McGuire-Dix-Lakehurst.",
    "WA": "Washington State hiring centers on Seattle and the Puget Sound area, including Naval Base Kitsap in Bremerton, with more openings in Spokane and Vancouver.",
    "WY": "Wyoming is the least populous state, so on-site listings are few; most are federal, including F.E. Warren Air Force Base in Cheyenne. Remote jobs are open to Wyoming applicants too.",
}


# ---------------------------------------------------------------- data
def load_feed() -> list[dict[str, Any]]:
    path = os.path.join(site_root(), "jobs.json")
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    now = time.time()
    out = []
    for j in d.get("jobs") or []:
        exp = j.get("expires_at")
        if exp and parse_ts(exp) and parse_ts(exp) < now:
            continue
        if not j.get("id") or not j.get("title"):
            continue
        out.append(j)
    return out


def load_direct() -> list[dict[str, Any]]:
    """Live jobs posted directly on YupHired (best effort; the DB may be absent in tests)."""
    if os.environ.get("SEO_NO_DIRECT") == "1":
        return []
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import accounts as A  # type: ignore
        import employers as E  # type: ignore
        conn = A.connect()
        try:
            return E.live_jobs(conn)
        finally:
            conn.close()
    except Exception as e:  # noqa: BLE001
        log("direct jobs unavailable: %s" % e)
        return []


def sort_jobs(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(jobs, key=lambda j: (0 if j.get("direct") else 1, -parse_ts(j.get("posted_at"))))


# ---------------------------------------------------------------- html shell
def initials(job: dict[str, Any]) -> str:
    return esc(str(job.get("company_initials") or "?"))


def card(job: dict[str, Any]) -> str:
    if job.get("direct"):
        href = job.get("url") or "/"
    else:
        href = "/job.html?id=" + urllib.request.quote(str(job["id"]), safe="")
    badges = []
    if job.get("direct"):
        badges.append('<span class="badge badge-direct">Posted directly on YupHired</span>')
    if job.get("is_remote"):
        badges.append('<span class="badge badge-remote">Remote (US)</span>')
    if not job.get("pay_listed", True):
        badges.append('<span class="badge badge-nopay">Pay not listed</span>')
    if job.get("pay_listed", True):
        salary = '<div class="salary">%s%s</div>' % (esc(str(job.get("salary_text") or "")),
                                                    ' <span class="est-flag">Estimated</span>' if job.get("salary_estimated") else "")
    else:
        salary = '<div class="salary salary-missing">Pay not listed</div>'
    foot = ("14-day reply standard" if job.get("reply_standard") else
            ("Apply on employer site" if job.get("direct") else
             ("Listed via Jooble" + (" · original source: " + esc(str(job.get("original_source"))) if job.get("original_source") else "")
              if job.get("source") == "jooble" else "Listed on " + esc(str(job.get("source_name") or "")))))
    return (
        '<a class="job-card%s" href="%s"><div class="job-card-top"><div class="mono">%s</div><div>'
        '<p class="company-name">%s</p>%s</div></div><h3>%s</h3><div class="meta"><span>%s</span></div>%s'
        '<div class="card-foot"><span class="source-line">%s</span></div></a>'
    ) % (" is-direct" if job.get("direct") else "", esc(href), initials(job), esc(str(job.get("company") or "")),
         ('<div class="badge-row">%s</div>' % "".join(badges)) if badges else "", esc(str(job.get("title") or "")),
         esc(str(job.get("location") or "")), salary, foot)


def shell_parts() -> tuple[str, str]:
    """Header and footer taken from a normal site page so landing pages stay in sync."""
    raw = open(os.path.join(site_root(), "about.html"), encoding="utf-8").read()
    head_end = raw.index('<main id="main">')
    header = raw[raw.index("<body>") + len("<body>"):head_end]
    footer = raw[raw.index("</main>") + len("</main>"):]

    def root_rel(m: re.Match) -> str:
        attr, val = m.group(1), m.group(2)
        if re.match(r"(https?:|mailto:|tel:|/|#|data:)", val):
            return m.group(0)
        return '%s="/%s"' % (attr, val)

    fix = lambda s: re.sub(r'\b(href|src)="([^"]*)"', root_rel, s)  # noqa: E731
    header = fix(header).replace(' aria-current="page"', "")
    footer = fix(footer)
    footer = footer.replace('href="/index.html#openings"', 'href="/#openings"').replace('href="/index.html"', 'href="/"')
    header = header.replace('href="/index.html#openings"', 'href="/#openings"').replace('href="/index.html"', 'href="/"')
    return header, footer


def head_block(title: str, desc: str, canon: str, robots: str, ld: list[dict[str, Any]]) -> str:
    t, d = esc(title), esc(desc)
    parts = [
        '<meta charset="utf-8">', '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>%s</title>" % t, '<meta name="description" content="%s">' % d,
        '<link rel="icon" href="/favicon.svg?v=20261129-1335" type="image/svg+xml">',
        '<link rel="icon" href="/favicon.ico" sizes="any">',
        '<link rel="apple-touch-icon" href="/apple-touch-icon.png" sizes="180x180">',
        '<link rel="stylesheet" href="/styles.css?v=%s">' % CSS_V, '<meta name="theme-color" content="#1e3a8a">',
        '<meta name="robots" content="%s">' % robots, '<link rel="canonical" href="%s">' % esc(canon),
        '<meta property="og:type" content="website">', '<meta property="og:site_name" content="YupHired">',
        '<meta property="og:title" content="%s">' % t, '<meta property="og:description" content="%s">' % d,
        '<meta property="og:url" content="%s">' % esc(canon), '<meta property="og:image" content="%s">' % OG_IMAGE,
        '<meta name="twitter:card" content="summary_large_image">', '<meta name="twitter:title" content="%s">' % t,
        '<meta name="twitter:description" content="%s">' % d, '<meta name="twitter:image" content="%s">' % OG_IMAGE,
    ]
    for obj in ld:
        parts.append('<script type="application/ld+json">%s</script>' % json.dumps(obj, ensure_ascii=False).replace("</", "<\\/"))
    parts.append('<script src="/analytics.js?v=20261130-1601" defer></script>')
    return "<head>\n  " + "\n  ".join(parts) + "\n</head>"


def breadcrumb(items: list[tuple[str, str]]) -> dict[str, Any]:
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": SITE + p}
                                for i, (n, p) in enumerate(items)]}


def search_form() -> str:
    return ('<div class="jobs-search"><form class="searchbox" action="/" method="get" role="search">'
            '<div class="field"><label for="q">Job title or keyword</label><input id="q" name="q" type="search" placeholder="Nurse, analyst, driver…"></div>'
            '<div class="field"><label for="loc">City, state, or Remote</label><input id="loc" name="loc" type="text" placeholder="City, State or Remote"></div>'
            '<button class="btn btn-primary" type="submit">'+BTN_LIST+'</button></form></div>')


def link_list(items: list[tuple[str, str]], label: str) -> str:
    return '<ul class="yh-linklist" aria-label="%s">%s</ul>' % (
        esc(label), "".join('<li><a href="%s">%s</a></li>' % (esc(p), esc(n)) for n, p in items))


HOW_IT_WORKS = ("YupHired is free to search. Employers who post directly on YupHired pledge to reply to every applicant within "
                "14 days (our No Ghosting standard) and show the pay up front; jobs from other boards are labeled with their "
                "source and you apply on that site. YupHired does not guarantee employment.")


def page_html(title: str, desc: str, canon: str, robots: str, ld: list[dict[str, Any]], crumbs_html: str, h1: str,
              lead: str, body: str, header: str, footer: str) -> str:
    return (
        '<!DOCTYPE html>\n<html lang="en">\n' + head_block(title, desc, canon, robots, ld) + "\n<body>\n"
        '<a class="skip" href="#main">Skip to content</a>' + header +
        '<main id="main">\n  <div class="page-hero"><div class="container page-intro">\n'
        '    <p class="crumbs">%s</p>\n    <h1>%s</h1>\n    <p class="lead">%s</p>\n  </div></div>\n'
        '  <section class="alt"><div class="container">\n%s\n  </div></section>\n</main>' % (crumbs_html, esc(h1), esc(lead), body) +
        footer
    )


def all_nav(place_counts: dict[str, int], type_counts: dict[str, int], city_counts: dict[str, int] | None = None) -> str:
    states = [(PLACES[c][0], place_path(c)) for c in sorted(PLACES, key=lambda c: PLACES[c][0])]
    types = [(TYPES[s][0], type_path(s)) for s in TYPES]
    out = ""
    cities = [(CITIES[s]["name"] + ", " + CITIES[s]["state"], city_path(s)) for s in CITIES if (city_counts or {}).get(s, 0) >= MIN_CITY_JOBS]
    if cities:
        out += '<h2 class="section-title yh-sub">Browse jobs by city</h2>' + link_list(cities, "Jobs by city")
    return (out + '<h2 class="section-title yh-sub">Browse jobs by state or territory</h2>' + link_list(states, "Jobs by state or territory") +
            '<h2 class="section-title yh-sub">Browse jobs by type</h2>' + link_list(types, "Jobs by type"))


def variant(key: str, n: int) -> int:
    return int(hashlib.md5(key.encode()).hexdigest(), 16) % n


# ---------------------------------------------------------------- page builders
def cta_desc(options: list[str]) -> str:
    return fit(options, 155)


def build_place(code: str, jobs_all: list[dict[str, Any]], onsite: list[dict[str, Any]], remote: list[dict[str, Any]],
                rx: dict[str, re.Pattern], header: str, footer: str, nav: str,
                city_counts: dict[str, int] | None = None) -> tuple[str, str, bool, int]:
    name, slug, capital, region = PLACES[code]
    path = place_path(code)
    canon = SITE + path
    n = len(onsite)
    indexable = n >= MIN_PLACE_JOBS
    where = "in " + name if code != "DC" else "in Washington, DC"
    place_phrase = name if code != "DC" else "Washington, DC"
    tag = "%s (%s)" % (name, code) if code != "DC" else name
    # facts for unique copy
    tcount: dict[str, int] = {}
    for j in onsite:
        for t in job_types(j, rx):
            if t not in ("remote", "government"):
                tcount[t] = tcount.get(t, 0) + 1
    top_types = [(t, c) for t, c in sorted(tcount.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
    top_cities = top_counts([city_label(j) for j in onsite], 3)
    employers = top_counts([j["company"] for j in onsite], 3)
    srcs = top_counts([j.get("source_name") or SOURCE_LABEL.get(j.get("source", ""), "") for j in onsite], 6)
    total_remote_share = 5 * round(20.0 * len(remote) / max(1, len(jobs_all)))  # nearest 5%, so one job more or less does not rewrite every page
    tl = [TYPES[t][0].lower() for t, _ in top_types[:2]]
    title = fit(["%s Jobs: Hiring Now in %s | YupHired" % (name, code) if code != "DC" else "Washington, DC Jobs: Hiring Now | YupHired",
                 "%s Jobs: Hiring Now | YupHired" % place_phrase, "%s Jobs | YupHired" % place_phrase], 60)
    if n:
        kinds = (", including " + join_and(tl)) if tl else ""
        short = "%s jobs: %d open in %s" % (place_phrase, n, code) if code != "DC" else "Washington, DC jobs: %d open" % n
        desc = cta_desc([
            "%s%s. Pay shown when listed, free, No Ghosting. %s" % (short, kinds, CTA_LIST),
            "%s. Pay shown when listed, free, No Ghosting. %s" % (short, CTA_LIST),
            "%s. Free, pay shown. %s" % (short, CTA_LIST)])
    else:
        desc = cta_desc(["No on-site jobs in %s right now, but remote U.S. jobs are open to you. Free, pay shown, No Ghosting. %s" % (place_phrase, CTA_LIST),
                         "No local jobs in %s right now; see remote U.S. jobs. %s" % (place_phrase, CTA_LIST)])
    v = variant(slug, 3)
    topc = top_cities[0][0] if top_cities else ""
    if n:
        lead = [
            "%s open on-site %s %s right now%s, plus %s open to applicants anywhere in the U.S." % (
                plural(n, "job"), "listing" if n == 1 else "listings", where, (", most of them in " + topc) if topc and len(top_cities) > 0 and top_cities[0][1] > 1 else "",
                plural(len(remote), "remote job")),
            "Looking for work %s? YupHired lists %s here today%s, with pay shown when the source provides it, and %s you can do from %s." % (
                where, plural(n, "on-site job"), (", led by " + topc) if topc else "", plural(len(remote), "remote job"), place_phrase),
            "Today's open jobs %s: %s on-site%s, plus %s that welcome applicants from %s." % (
                where, n, (" (most in " + topc + ")") if topc and top_cities[0][1] > 1 else "", plural(len(remote), "remote job"), place_phrase),
        ][v]
    else:
        lead = "We don't have on-site job listings %s right now. Remote jobs open to applicants anywhere in the U.S. are below, and this page fills in when new local jobs arrive." % where
    paras = []
    if n:
        bits = []
        top_cities = [c for c in top_cities if c[1] > 1] or top_cities[:1]
        if top_cities:
            bits.append("Listings %s are concentrated in %s." % (where, join_and(["%s (%d)" % c for c in top_cities])))
        if top_types:
            bits.append("The most common kinds of work are %s." % join_and(["%s (%d)" % (TYPES[t][0].lower(), c) for t, c in top_types]))
        if employers:
            bits.append("Employers hiring %s include %s." % (where, join_and([e for e, _ in employers])))
        paras.append(" ".join(bits))
        ps = pay_sentence(onsite, where)
        if ps:
            paras.append(ps)
        paras.append("Remote work: about %d%% of YupHired's current listings are remote and open to applicants in %s, so you can also look beyond local employers." % (
            total_remote_share, place_phrase))
    if code in STATE_NOTES:
        paras.append(STATE_NOTES[code])
    elif region == "territory":
        paras.append("%s is a U.S. territory%s. YupHired covers every state, Washington, DC and all five inhabited territories, so job seekers there are not left out." % (name, " whose capital is %s" % capital if capital else ""))
    elif code == "DC":
        paras.append("Washington, DC is the nation's capital and home to many federal agencies, which is why a large share of its listings are federal jobs with pay shown.")
    else:
        paras.append("%s is in the %s region of the U.S.; its capital is %s. Government employers post openings across the state, and many private employers hire remotely for people who live here." % (name, region, capital))
    if srcs:
        paras.append("These listings come from %s. Each one links to its source listing for the full posting and the application." % ", ".join("%s (%d)" % c for c in srcs))
    paras.append(HOW_IT_WORKS)
    top = sort_jobs(onsite)[:MAX_LIST]
    body = search_form()
    body += '<h2 class="section-title yh-sub">%s</h2>' % esc(("%s open %s" % (plural(n, "job"), where)) if n else "On-site jobs " + where)
    if top:
        body += '<div class="job-grid">%s</div>' % "".join(card(j) for j in top)
        if n > len(top):
            body += '<p class="fine">Showing the newest %d of %d. Use the search box above to narrow the rest.</p>' % (len(top), n)
    else:
        body += '<p class="section-sub">No on-site listings %s at the moment.</p>' % esc(where)
    own = [(CITIES[s]["name"] + ", " + code, city_path(s)) for s in CITIES if CITIES[s]["state"] == code and (city_counts or {}).get(s, 0) >= MIN_CITY_JOBS]
    if own:
        body += '<h2 class="section-title yh-sub">Jobs by city %s</h2>%s' % (esc(where), link_list(own, "Jobs by city in " + name))
    rem = sort_jobs(remote)[:6]
    if rem:
        body += ('<h2 class="section-title yh-sub">Remote jobs you can do from %s</h2><div class="job-grid">%s</div>'
                 '<p><a class="btn btn-ghost" href="/job-types/remote/">Click here to see all remote jobs</a></p>') % (esc(place_phrase), "".join(card(j) for j in rem))
    body += '<h2 class="section-title yh-sub">About job hunting %s</h2>%s' % (esc(where), "".join("<p>%s</p>" % esc(p) for p in paras if p))
    body += nav
    crumbs = '<a href="/">Home</a> · <a href="/jobs-in/">Jobs by state</a> · %s' % esc(name)
    ld = [breadcrumb([("Home", "/"), ("Jobs by state", "/jobs-in/"), (name, path)])]
    robots = "index,follow" if indexable else "noindex,follow"
    h1 = "Jobs in %s" % place_phrase
    return path, page_html(title, desc, canon, robots, ld, crumbs, h1, lead, body, header, footer), indexable, n


def build_city(slug: str, onsite: list[dict[str, Any]], remote_n: int, rx: dict[str, re.Pattern], header: str, footer: str, nav: str) -> tuple[str, str, bool, int]:
    c = CITIES[slug]
    name, code, label = c["name"], c["state"], c["label"]
    st_name, st_slug = PLACES[code][0], PLACES[code][1]
    path = city_path(slug)
    canon = SITE + path
    n = len(onsite)
    indexable = n >= MIN_CITY_JOBS
    nyc = slug == "new-york-city"
    if nyc:
        title = fit(["NYC Jobs: New York City Job Search, Hiring Now | YupHired", "NYC Jobs: New York City Job Search | YupHired", "NYC Jobs | YupHired"], 60)
        h1 = "Jobs in New York City (NYC)"
        what = "New York City"
        desc = cta_desc([
            "NYC job search: %d open jobs in New York City, from city agencies to federal roles. Pay shown, free, No Ghosting. %s" % (n, CTA_LIST),
            "Jobs NYC: %d open jobs in New York City. Pay shown, free, No Ghosting. %s" % (n, CTA_LIST),
            "Jobs NYC: %d open jobs. Free, pay shown. %s" % (n, CTA_LIST)])
    else:
        title = fit(["%s Jobs: Hiring Now in %s | YupHired" % (name, code), "%s Jobs | YupHired" % name], 60)
        h1 = "Jobs in %s, %s" % (name, code)
        what = "%s, %s" % (name, code)
        desc = cta_desc([
            "%d open jobs in %s, %s. Pay shown when listed, free, No Ghosting. %s" % (n, name, st_name, CTA_LIST),
            "%d open jobs in %s, %s. Free, pay shown. %s" % (n, name, code, CTA_LIST)])
    tcount: dict[str, int] = {}
    for j in onsite:
        for t in job_types(j, rx):
            if t not in ("remote", "government"):
                tcount[t] = tcount.get(t, 0) + 1
    top_types = [(t, k) for t, k in sorted(tcount.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
    employers = top_counts([j["company"] for j in onsite], 4)
    srcs = top_counts([j.get("source_name") or SOURCE_LABEL.get(j.get("source", ""), "") for j in onsite], 6)
    gov = sum(1 for j in onsite if j.get("source") in GOV_SOURCES)
    lead = ("%s open on-site in %s today%s, with pay shown when the source lists it. %s" % (
        plural(n, "job"), what,
        (", from city agencies and federal employers" if nyc else (", %d from government employers" % gov if gov else "")),
        ("Searching for jobs in NYC? Every listing links to its source listing." if nyc else "Each listing links to its source listing."))) if n else (
        "We have no on-site listings in %s right now. See all of %s or remote jobs open to applicants anywhere in the U.S." % (what, st_name))
    paras = []
    if n:
        bits = []
        if top_types:
            bits.append("The most common kinds of work in %s are %s." % (what, join_and(["%s (%d)" % (TYPES[t][0].lower(), k) for t, k in top_types])))
        if employers:
            bits.append("Employers hiring include %s." % join_and([e for e, _ in employers]))
        paras.append(" ".join(bits))
        ps = pay_sentence(onsite, "in " + what)
        if ps:
            paras.append(ps)
        paras.append("%d remote jobs open to applicants in %s are also listed on YupHired." % (remote_n, st_name))
    if nyc:
        paras.append("City agencies post openings on NYC Jobs and the data is published through NYC Open Data; YupHired shows them with their pay range and links to the official posting on cityjobs.nyc.gov to apply.")
    paras.append("This page covers %s only. For the rest of %s, see the state page." % (what, st_name))
    if srcs:
        paras.append("These listings come from %s. Each one links to its source listing for the full posting and the application." % ", ".join("%s (%d)" % s_ for s_ in srcs))
    paras.append(HOW_IT_WORKS)
    top = sort_jobs(onsite)[:MAX_LIST]
    body = search_form()
    body += '<h2 class="section-title yh-sub">%s</h2>' % esc("%s open in %s" % (plural(n, "job"), what))
    if top:
        body += '<div class="job-grid">%s</div>' % "".join(card(j) for j in top)
        if n > len(top):
            body += '<p class="fine">Showing the newest %d of %d. Use the search box above to narrow the rest.</p>' % (len(top), n)
    body += '<p><a class="btn btn-ghost" href="%s">Click here to see all jobs in %s</a></p>' % (esc(place_path(code)), esc(st_name))
    body += '<h2 class="section-title yh-sub">About job hunting in %s</h2>%s' % (esc(name), "".join("<p>%s</p>" % esc(p) for p in paras if p))
    body += nav
    crumbs = '<a href="/">Home</a> · <a href="/jobs-in/">Jobs by state</a> · <a href="%s">%s</a> · %s' % (esc(place_path(code)), esc(st_name), esc(name))
    ld = [breadcrumb([("Home", "/"), ("Jobs by state", "/jobs-in/"), (st_name, place_path(code)), (name, path)])]
    robots = "index,follow" if indexable else "noindex,follow"
    return path, page_html(title, desc, canon, robots, ld, crumbs, h1, lead, body, header, footer), indexable, n


TYPE_TITLES = {
    "remote": ["Remote Jobs: Work From Home, Pay Shown | YupHired", "Remote Jobs: Work From Home | YupHired"],
    "government": ["Government Jobs: Federal, State & City Hiring | YupHired", "Government Jobs: Federal & City | YupHired"],
    "healthcare": ["Healthcare Jobs: Nursing, Clinical & More | YupHired", "Healthcare Jobs: Hiring Now | YupHired"],
}
TYPE_PHRASE = {"remote": "remote jobs you can do from home anywhere in the U.S",
               "government": "government jobs at federal, state and city agencies",
               "healthcare": "healthcare jobs in nursing, clinical and behavioral health"}


def build_type(slug: str, jobs: list[dict[str, Any]], rx: dict[str, re.Pattern], header: str, footer: str, nav: str) -> tuple[str, str, bool, int]:
    label, _, definition = TYPES[slug]
    path = type_path(slug)
    canon = SITE + path
    n = len(jobs)
    indexable = n >= MIN_TYPE_JOBS
    noun = label + " Jobs"
    title = fit(TYPE_TITLES.get(slug, []) + ["%s: Hiring Now, Pay Shown | YupHired" % noun, "%s: Hiring Now | YupHired" % noun, "%s | YupHired" % noun], 60)
    phrase = TYPE_PHRASE.get(slug, "%s in the U.S." % noun.lower())
    desc = cta_desc(["%d %s. Pay shown when listed, free, No Ghosting. %s" % (n, phrase, CTA_LIST),
                     "%d %s. Free, pay shown. %s" % (n, phrase, CTA_LIST),
                     "%d %s. %s" % (n, noun.lower(), CTA_LIST)])
    places: dict[str, int] = {}
    for j in jobs:
        if j.get("state") in PLACES and not j.get("is_remote"):
            places[j["state"]] = places.get(j["state"], 0) + 1
    top_places = [(c, k) for c, k in sorted(places.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]
    employers: dict[str, int] = {}
    for j in jobs:
        employers[j["company"]] = employers.get(j["company"], 0) + 1
    top_emp = [e for e, _ in sorted(employers.items(), key=lambda kv: (-kv[1], kv[0]))[:4]]
    remote_n = sum(1 for j in jobs if j.get("is_remote"))
    lead = "%s Right now YupHired lists %s in this group%s." % (
        definition, plural(n, "open job"), (", %d of them remote" % remote_n) if remote_n and slug != "remote" else "")
    paras = []
    if top_emp:
        paras.append("Employers with listings here include %s." % join_and(top_emp))
    ps = pay_sentence(jobs, "")
    if ps:
        paras.append(ps.replace("salaries  run", "salaries run"))
    if slug == "remote":
        paras.append("Every remote listing here is open to applicants in the United States. Check each posting for time-zone or state requirements before you apply.")
    paras.append(HOW_IT_WORKS)
    body = search_form()
    body += '<h2 class="section-title yh-sub">%s</h2>' % esc("%d open %s" % (n, noun.lower()))
    top = sort_jobs(jobs)[:MAX_LIST]
    if top:
        body += '<div class="job-grid">%s</div>' % "".join(card(j) for j in top)
    if n > len(top):
        body += '<p class="fine">Showing the newest %d of %d. Use the search box above to narrow the rest.</p>' % (len(top), n)
    if top_places:
        body += '<h2 class="section-title yh-sub">Where %s are hiring</h2>%s' % (esc(noun.lower()), link_list(
            [("%s (%d)" % (PLACES[c][0], k), place_path(c)) for c, k in top_places], "Top places"))
    body += '<h2 class="section-title yh-sub">About %s</h2>%s' % (esc(noun.lower()), "".join("<p>%s</p>" % esc(p) for p in paras))
    body += nav
    crumbs = '<a href="/">Home</a> · <a href="/job-types/">Jobs by type</a> · %s' % esc(label)
    ld = [breadcrumb([("Home", "/"), ("Jobs by type", "/job-types/"), (label, path)])]
    robots = "index,follow" if indexable else "noindex,follow"
    return path, page_html(title, desc, canon, robots, ld, crumbs, noun, lead, body, header, footer), indexable, n


def build_hub(kind: str, place_counts: dict[str, int], type_counts: dict[str, int], header: str, footer: str,
              city_counts: dict[str, int] | None = None) -> tuple[str, str, bool, int]:
    if kind == "places":
        path, name = "/jobs-in/", "Jobs by State and Territory"
        title = "Jobs by State & Territory: Find Local Jobs | YupHired"
        desc = "Find jobs in all 50 states, DC, Puerto Rico, Guam and the U.S. territories. Free, pay shown, No Ghosting. Click here to see today's openings."
        lead = "YupHired covers every U.S. state, Washington, DC and all five inhabited territories. Pick a place to see its open jobs."
        cities = [("%s, %s (%d)" % (CITIES[s]["name"], CITIES[s]["state"], k), city_path(s)) for s, k in (city_counts or {}).items() if k >= MIN_CITY_JOBS]
        items = [("%s (%d on-site)" % (PLACES[c][0], place_counts.get(c, 0)) if place_counts.get(c) else PLACES[c][0], place_path(c))
                 for c in sorted(PLACES, key=lambda c: PLACES[c][0])]
        body = ((('<h2 class="section-title yh-sub">Popular cities</h2>' + link_list(cities, "Jobs by city")) if cities else "") +
                '<h2 class="section-title yh-sub">States and territories</h2>' + link_list(items, "Jobs by state or territory") +
                '<h2 class="section-title yh-sub">Browse jobs by type</h2>' + link_list([(TYPES[s][0], type_path(s)) for s in TYPES], "Jobs by type"))
        crumbs = '<a href="/">Home</a> · Jobs by state'
        h1 = "Jobs by State and Territory"
        ld = [breadcrumb([("Home", "/"), ("Jobs by state", path)])]
    else:
        path, name = "/job-types/", "Jobs by Type"
        title = "Jobs by Type: Remote, Healthcare, IT & More | YupHired"
        desc = "Browse U.S. jobs by type: remote, government, healthcare, IT, support, sales and more. Free, pay shown. Click here to see today's openings."
        lead = "Browse open jobs by kind of work. Every list is live, shows pay when the source provides it, and links to its source listing."
        items = [("%s (%d)" % (TYPES[s][0], type_counts.get(s, 0)) if type_counts.get(s) else TYPES[s][0], type_path(s)) for s in TYPES]
        body = link_list(items, "Jobs by type") + '<h2 class="section-title yh-sub">Browse jobs by state or territory</h2>' + link_list(
            [(PLACES[c][0], place_path(c)) for c in sorted(PLACES, key=lambda c: PLACES[c][0])], "Jobs by state or territory")
        crumbs = '<a href="/">Home</a> · Jobs by type'
        h1 = "Jobs by Type"
        ld = [breadcrumb([("Home", "/"), ("Jobs by type", path)])]
    body = '<p>%s</p>%s' % (esc(HOW_IT_WORKS), body)
    return path, page_html(title, desc, SITE + path, "index,follow", ld, crumbs, h1, lead, body, header, footer), True, 0


# ---------------------------------------------------------------- generate
def generate(write: bool = True) -> dict[str, dict[str, Any]]:
    root = site_root()
    feed = load_feed()
    direct = load_direct()
    jobs = direct + feed
    rx = compile_types()
    header, footer = shell_parts()
    onsite_by: dict[str, list[dict[str, Any]]] = {c: [] for c in PLACES}
    city_by: dict[str, list[dict[str, Any]]] = {s: [] for s in CITIES}
    remote_all: list[dict[str, Any]] = []
    for j in jobs:
        if j.get("is_remote"):
            remote_all.append(j)
        # on-site (or hybrid) jobs in a place; remote jobs based in a state are listed as remote
        if not j.get("is_remote") and j.get("state") in onsite_by:
            onsite_by[j["state"]].append(j)
            cs = city_of(j)
            if cs:
                city_by[cs].append(j)
    type_jobs: dict[str, list[dict[str, Any]]] = {s: [j for j in jobs if type_matches(s, j, rx)] for s in TYPES}
    place_counts = {c: len(v) for c, v in onsite_by.items()}
    type_counts = {s: len(v) for s, v in type_jobs.items()}
    city_counts = {s: len(v) for s, v in city_by.items()}
    nav = all_nav(place_counts, type_counts, city_counts)
    pages: dict[str, dict[str, Any]] = {}

    def add(res: tuple[str, str, bool, int]) -> None:
        path, doc, idx, n = res
        pages[path] = {"html": doc, "indexable": idx, "jobs": n}

    for c in PLACES:
        add(build_place(c, jobs, onsite_by[c], remote_all, rx, header, footer, nav, city_counts))
    for s in CITIES:
        add(build_city(s, city_by[s], len(remote_all), rx, header, footer, nav))
    for s in TYPES:
        add(build_type(s, type_jobs[s], rx, header, footer, nav))
    add(build_hub("places", place_counts, type_counts, header, footer, city_counts))
    add(build_hub("types", place_counts, type_counts, header, footer))
    # direct employer job pages are rendered by the API; list them for the sitemap and IndexNow
    direct_urls = {}
    for j in direct:
        direct_urls[j["url"]] = hashlib.sha256(json.dumps([j.get("title"), j.get("posted_at"), j.get("expires_at"), j.get("salary_text"),
                                                            j.get("excerpt")], sort_keys=True).encode()).hexdigest()[:16]
    static_urls = {}
    for name in STATIC_PAGES:
        try:
            raw = open(os.path.join(root, name or "index.html"), "rb").read()
            static_urls["/" + name] = hashlib.sha256(raw).hexdigest()[:16]
        except OSError:
            pass
    if write:
        for path, p in pages.items():
            d = os.path.join(root, path.strip("/"))
            os.makedirs(d, exist_ok=True)
            tmp = os.path.join(d, ".index.html.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(p["html"])
            os.replace(tmp, os.path.join(d, "index.html"))
    for p in pages.values():
        p["hash"] = hashlib.sha256(p["html"].encode()).hexdigest()[:16]
    return {"pages": pages, "direct": direct_urls, "static": static_urls, "stats": {"jobs": len(jobs), "direct": len(direct), "feed": len(feed)}}  # type: ignore[return-value]


# ---------------------------------------------------------------- state / sitemap / IndexNow
def load_state() -> dict[str, Any]:
    try:
        with open(state_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"urls": {}}


def save_state(st: dict[str, Any]) -> None:
    p = state_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(st, f, indent=1, sort_keys=True)
        os.replace(p + ".tmp", p)
    except OSError as e:
        log("could not save state: %s" % e)


def update_state(res: dict[str, Any]) -> list[str]:
    """Update per-URL hash/lastmod. Returns indexable URLs that are new or changed."""
    st = load_state()
    urls = st.setdefault("urls", {})
    changed: list[str] = []
    seen = set()
    entries = {SITE + p: (v["hash"], v["indexable"]) for p, v in res["pages"].items()}
    entries.update({SITE + p: (h, True) for p, h in res["direct"].items()})
    entries.update({SITE + p: (h, True) for p, h in res.get("static", {}).items()})
    for url, (h, idx) in entries.items():
        seen.add(url)
        cur = urls.get(url)
        if not cur or cur.get("hash") != h:
            urls[url] = {"hash": h, "lastmod": today(), "indexable": idx, "pinged": False}
        else:
            cur["indexable"] = idx
        if idx and not urls[url].get("pinged"):
            changed.append(url)
    for url in list(urls):
        if url not in seen and url.startswith(SITE + "/jobs/yh-"):
            del urls[url]
    st["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    save_state(st)
    return changed


def indexable_entries() -> list[tuple[str, str]]:
    """(absolute URL, lastmod) for generated landing pages that are indexable (used by sitemap.xml)."""
    st = load_state()
    out = []
    for url, v in sorted(st.get("urls", {}).items()):
        if v.get("indexable") and not url.startswith(SITE + "/jobs/yh-"):
            out.append((url, v.get("lastmod") or today()))
    return out


def indexnow(urls: list[str]) -> bool:
    if not urls or os.environ.get("SEO_PING", "1") == "0":
        return False
    payload = json.dumps({"host": HOST, "key": INDEXNOW_KEY, "keyLocation": "%s/%s.txt" % (SITE, INDEXNOW_KEY),
                          "urlList": urls[:9000]}).encode()
    req = urllib.request.Request("https://api.indexnow.org/IndexNow", data=payload, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "YupHired-IndexNow/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            log("IndexNow: HTTP %s for %d URLs" % (r.status, len(urls)))
            return r.status in (200, 202)
    except Exception as e:  # noqa: BLE001
        log("IndexNow failed: %s" % e)
        return False


def mark_pinged(urls: list[str]) -> None:
    st = load_state()
    for u in urls:
        if u in st.get("urls", {}):
            st["urls"][u]["pinged"] = True
    save_state(st)


def run(ping: bool = True) -> dict[str, Any]:
    import fcntl
    with open(os.environ.get("SEO_LOCK", "/tmp/yuphired-seo.lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)  # one generator at a time (entrypoint loop vs API kick)
        return _run(ping)


def _run(ping: bool) -> dict[str, Any]:
    res = generate(True)
    changed = update_state(res)
    idx = sum(1 for p in res["pages"].values() if p["indexable"])
    log("wrote %d pages (%d indexable, %d noindex); jobs=%s; %d new/changed URLs" % (
        len(res["pages"]), idx, len(res["pages"]) - idx, res["stats"], len(changed)))
    if ping and os.environ.get("SEO_PING", "1") != "0" and changed:
        if indexnow(changed):
            mark_pinged(changed)
    return res


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--ping":
        ok = indexnow(sys.argv[2:])
        sys.exit(0 if ok else 1)
    try:
        run()
    except Exception as e:  # noqa: BLE001
        log("generation failed (site keeps serving the previous pages): %r" % e)
        sys.exit(1)
