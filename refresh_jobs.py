#!/usr/bin/env python3
"""Pull official job-board APIs into jobs.json for YupHired.

Keys (optional) come from the environment — never from the repo or client JS:
  USAJOBS_API_KEY, USAJOBS_EMAIL
  ADZUNA_APP_ID, ADZUNA_APP_KEY  (not used unless both are set; commercial licence needed after trial)
  JOOBLE_API_KEY  (Jooble REST API, 100 requests/day; never printed or written to disk)

Sources used without keys, per their official API terms:
  Remotive, Remote OK, Jobicy, Himalayas (remote roles open to US applicants)
  NYC Jobs Postings (NYC Open Data, on-site New York City government jobs)
"""
from __future__ import annotations

import html as htmlmod
import json
import os
import re
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any

from cities import CITIES, city_of

UA = "YupHired/1.0 (+https://yuphired.com; q8cm54wc@mail.grokbot.com)"
TIMEOUT = 30
MAX_JOBS = int(os.environ.get("MAX_JOBS") or 600)  # 500 before Jooble (+~100 Jooble jobs; other sources unchanged)
DESC_MAX = 3000
EXCERPT_MAX = 280
MAX_AGE_DAYS = 45
OUT_PATH = os.environ.get("JOBS_JSON_PATH", "/usr/share/nginx/html/jobs.json")
# Keep at least this many on-site jobs per state/territory when a source has any.
MIN_JOBS_PER_PLACE = 3
# Listings with more duty stations than this are last-resort coverage only.
MEGA_LOCATION_COUNT = 20

US_POS = (
    "usa", "u.s.", "u.s.a", "united states", "us only", "us-only",
    "united states of america", "north america", "americas",
    "worldwide", "anywhere", "remote", "work from anywhere",
)
US_STRONG = (
    "usa", "u.s.", "united states", "us only", "us-only",
    "united states of america",
)
NON_US_ONLY = (
    "uk only", "united kingdom only", "europe only", "eu only",
    "asia only", "india only", "canada only", "australia only",
    "latam only", "germany only", "emea only",
)
US_STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "PR": "Puerto Rico", "GU": "Guam",
    "VI": "U.S. Virgin Islands", "AS": "American Samoa", "MP": "Northern Mariana Islands",
}
_NAME2CODE = {v.lower(): k for k, v in US_STATE_NAMES.items()}
_NAME2CODE.update({"virgin islands": "VI", "washington dc": "DC", "washington, d.c.": "DC"})
_NAMES_LONGEST = sorted(_NAME2CODE, key=len, reverse=True)
_CODE_RE = re.compile(r"(?:^|,)\s*([A-Z]{2})\b(?:\s+\d{5})?")
_NAME_RES = [
    (re.compile(r"(^|[^a-z])" + re.escape(name) + r"([^a-z]|$)"), name)
    for name in _NAMES_LONGEST
]
_DC_RE = re.compile(r"\bd\.?c\.?\b")


def us_state(location: str) -> str:
    """USPS code for a US state, DC or territory named in a location string ('' if none)."""
    s = (location or "").strip()
    if not s:
        return ""
    if s in US_STATE_NAMES:
        return s
    low = s.lower()
    if low in _NAME2CODE:
        if low == "washington":
            return "WA"
        return _NAME2CODE[low]
    for m in _CODE_RE.finditer(s):
        if m.group(1) in US_STATE_NAMES:
            return m.group(1)
    for rx, name in _NAME_RES:
        if rx.search(low):
            if name == "washington" and _DC_RE.search(low):
                return "DC"
            return _NAME2CODE[name]
    return ""


# Extra USAJOBS LocationName values (city or installation) used when a state
# would otherwise be crowded out of the nationwide newest-listings pull.
STATE_HUBS: dict[str, list[str]] = {
    "AL": ["Montgomery, Alabama", "Birmingham, Alabama", "Huntsville, Alabama", "Mobile, Alabama"],
    "AK": ["Anchorage, Alaska", "Fairbanks, Alaska", "Juneau, Alaska", "Joint Base Elmendorf-Richardson, Alaska"],
    "AZ": ["Phoenix, Arizona", "Tucson, Arizona", "Flagstaff, Arizona", "Yuma, Arizona"],
    "AR": ["Little Rock, Arkansas", "Fort Smith, Arkansas", "Fayetteville, Arkansas", "Pine Bluff, Arkansas"],
    "CA": ["Sacramento, California", "Los Angeles, California", "San Diego, California", "San Francisco, California"],
    "CO": ["Denver, Colorado", "Colorado Springs, Colorado", "Aurora, Colorado", "Fort Collins, Colorado"],
    "CT": ["Hartford, Connecticut", "New Haven, Connecticut", "Bridgeport, Connecticut", "New London, Connecticut"],
    "DE": ["Dover, Delaware", "Wilmington, Delaware", "Dover AFB, Delaware", "New Castle, Delaware"],
    "DC": ["Washington, District of Columbia"],
    "FL": ["Tallahassee, Florida", "Miami, Florida", "Jacksonville, Florida", "Tampa, Florida", "Orlando, Florida"],
    "GA": ["Atlanta, Georgia", "Augusta, Georgia", "Savannah, Georgia", "Columbus, Georgia"],
    "HI": ["Honolulu, Hawaii", "Pearl Harbor, Hawaii", "Hilo, Hawaii"],
    "ID": ["Boise, Idaho", "Idaho Falls, Idaho", "Pocatello, Idaho"],
    "IL": ["Springfield, Illinois", "Chicago, Illinois", "Rock Island, Illinois", "Great Lakes, Illinois"],
    "IN": ["Indianapolis, Indiana", "Fort Wayne, Indiana", "South Bend, Indiana"],
    "IA": ["Des Moines, Iowa", "Cedar Rapids, Iowa", "Iowa City, Iowa", "Davenport, Iowa"],
    "KS": ["Topeka, Kansas", "Wichita, Kansas", "Kansas City, Kansas", "Fort Riley, Kansas"],
    "KY": ["Frankfort, Kentucky", "Louisville, Kentucky", "Lexington, Kentucky", "Fort Knox, Kentucky"],
    "LA": ["Baton Rouge, Louisiana", "New Orleans, Louisiana", "Shreveport, Louisiana"],
    "ME": ["Augusta, Maine", "Portland, Maine", "Bangor, Maine", "Kittery, Maine"],
    "MD": ["Annapolis, Maryland", "Baltimore, Maryland", "Bethesda, Maryland", "Fort Meade, Maryland"],
    "MA": ["Boston, Massachusetts", "Worcester, Massachusetts", "Springfield, Massachusetts", "Hanscom AFB, Massachusetts"],
    "MI": ["Lansing, Michigan", "Detroit, Michigan", "Grand Rapids, Michigan", "Battle Creek, Michigan"],
    "MN": ["Saint Paul, Minnesota", "Minneapolis, Minnesota", "Duluth, Minnesota", "Rochester, Minnesota"],
    "MS": ["Jackson, Mississippi", "Gulfport, Mississippi", "Biloxi, Mississippi", "Keesler AFB, Mississippi"],
    "MO": ["Jefferson City, Missouri", "Kansas City, Missouri", "St. Louis, Missouri", "Fort Leonard Wood, Missouri"],
    "MT": ["Helena, Montana", "Billings, Montana", "Missoula, Montana", "Malmstrom AFB, Montana"],
    "NE": ["Lincoln, Nebraska", "Omaha, Nebraska", "Offutt AFB, Nebraska"],
    "NV": ["Carson City, Nevada", "Las Vegas, Nevada", "Reno, Nevada", "Nellis AFB, Nevada"],
    "NH": ["Concord, New Hampshire", "Manchester, New Hampshire", "Portsmouth, New Hampshire", "Nashua, New Hampshire"],
    "NJ": ["Trenton, New Jersey", "Newark, New Jersey", "Jersey City, New Jersey", "Joint Base McGuire-Dix-Lakehurst, New Jersey"],
    "NM": ["Santa Fe, New Mexico", "Albuquerque, New Mexico", "Las Cruces, New Mexico", "Kirtland AFB, New Mexico"],
    "NY": ["Albany, New York", "New York, New York", "Buffalo, New York", "Syracuse, New York"],
    "NC": ["Raleigh, North Carolina", "Charlotte, North Carolina", "Fayetteville, North Carolina", "Camp Lejeune, North Carolina"],
    "ND": ["Bismarck, North Dakota", "Fargo, North Dakota", "Grand Forks, North Dakota", "Minot AFB, North Dakota"],
    "OH": ["Columbus, Ohio", "Cleveland, Ohio", "Cincinnati, Ohio", "Wright-Patterson AFB, Ohio"],
    "OK": ["Oklahoma City, Oklahoma", "Tulsa, Oklahoma", "Lawton, Oklahoma", "Tinker AFB, Oklahoma"],
    "OR": ["Salem, Oregon", "Portland, Oregon", "Eugene, Oregon"],
    "PA": ["Harrisburg, Pennsylvania", "Philadelphia, Pennsylvania", "Pittsburgh, Pennsylvania"],
    "RI": ["Providence, Rhode Island", "Newport, Rhode Island", "Warwick, Rhode Island"],
    "SC": ["Columbia, South Carolina", "Charleston, South Carolina", "Greenville, South Carolina", "Fort Jackson, South Carolina"],
    "SD": ["Pierre, South Dakota", "Sioux Falls, South Dakota", "Rapid City, South Dakota", "Ellsworth AFB, South Dakota"],
    "TN": ["Nashville, Tennessee", "Memphis, Tennessee", "Knoxville, Tennessee", "Chattanooga, Tennessee"],
    "TX": ["Austin, Texas", "Houston, Texas", "Dallas, Texas", "San Antonio, Texas", "Fort Worth, Texas", "El Paso, Texas"],
    "UT": ["Salt Lake City, Utah", "Ogden, Utah", "Provo, Utah", "Hill AFB, Utah"],
    "VT": ["Montpelier, Vermont", "Burlington, Vermont", "White River Junction, Vermont"],
    "VA": ["Richmond, Virginia", "Norfolk, Virginia", "Arlington, Virginia", "Alexandria, Virginia"],
    "WA": ["Olympia, Washington", "Seattle, Washington", "Tacoma, Washington", "Spokane, Washington"],
    "WV": ["Charleston, West Virginia", "Morgantown, West Virginia", "Huntington, West Virginia", "Martinsburg, West Virginia"],
    "WI": ["Madison, Wisconsin", "Milwaukee, Wisconsin", "Green Bay, Wisconsin"],
    "WY": ["Cheyenne, Wyoming", "Casper, Wyoming", "F.E. Warren AFB, Wyoming"],
    "PR": ["San Juan, Puerto Rico", "Ponce, Puerto Rico", "Bayamon, Puerto Rico"],
    "GU": ["Hagatna, Guam", "Barrigada, Guam", "Finegayan, Guam", "Santa Rita, Guam"],
    "VI": ["Charlotte Amalie, Virgin Islands", "Saint Thomas, Virgin Islands", "Saint Croix, Virgin Islands"],
    "AS": ["Pago Pago, American Samoa"],
    "MP": ["Saipan, Northern Mariana Islands", "Tinian, Northern Mariana Islands"],
}


def _subdiv_code(subdiv: str) -> str:
    s = (subdiv or "").strip()
    if not s:
        return ""
    if s in US_STATE_NAMES:
        return s
    return _NAME2CODE.get(s.lower(), "")


def _location_label(loc: dict[str, Any]) -> str:
    name = (loc.get("LocationName") or "").strip()
    subdiv = (loc.get("CountrySubDivisionCode") or "").strip()
    if name and (us_state(name) or _subdiv_code(name)):
        return name
    if name and _subdiv_code(subdiv) and not us_state(name):
        return f"{name}, {subdiv}"
    return name or subdiv


def usajobs_duty_stations(descriptor: dict[str, Any]) -> tuple[list[str], str]:
    """Return (duty station labels, display string) from a USAJOBS announcement.

    Keep at most one label per state so 1,000-location announcements stay cheap
    to parse and store on the 256MB machine.
    """
    display = (descriptor.get("PositionLocationDisplay") or "").strip()
    names: list[str] = []
    seen_labels: set[str] = set()
    seen_states: set[str] = set()
    raw = descriptor.get("PositionLocation") or []
    if not isinstance(raw, list):
        raw = []
    for loc in raw:
        if not isinstance(loc, dict):
            continue
        subdiv = (loc.get("CountrySubDivisionCode") or "").strip()
        code = _subdiv_code(subdiv)
        label = _location_label(loc)
        if not code and label:
            code = us_state(label)
        if code:
            if code in seen_states:
                continue
            seen_states.add(code)
        if label and label not in seen_labels:
            seen_labels.add(label)
            names.append(label)
        # All 50 states + territories already represented; stop scanning.
        if len(seen_states) >= len(US_STATE_NAMES):
            break
    return names, display


def coverage_states_from_locations(names: list[str], display: str) -> tuple[list[str], bool]:
    """USPS codes for on-site duty stations, plus whether the announcement is remote-only."""
    rem = is_remote(display) or (bool(names) and all(is_remote(n) for n in names))
    states: list[str] = []
    seen: set[str] = set()
    for name in names:
        if is_remote(name):
            continue
        code = us_state(name)
        if code and code not in seen:
            seen.add(code)
            states.append(code)
    if not states and not rem:
        code = us_state(display)
        if code:
            states.append(code)
    return states, rem


def locations_by_state(names: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in names:
        if is_remote(name):
            continue
        code = us_state(name)
        if code and code not in out:
            out[code] = name
    return out


def pin_location(names: list[str], display: str, prefer_state: str | None = None) -> tuple[str, str]:
    """Choose a display location and state code, preferring an under-covered state."""
    states, rem = coverage_states_from_locations(names, display)
    by_state = locations_by_state(names)
    if prefer_state and prefer_state in by_state:
        return by_state[prefer_state], prefer_state
    if rem and not states:
        return display or names[0] if (display or names) else "Remote", ""
    if len(states) == 1:
        code = states[0]
        return by_state.get(code) or display or "United States", code
    if display and us_state(display):
        return display, us_state(display)
    if names:
        return names[0], us_state(names[0])
    return display or "United States", us_state(display)


def job_coverage_states(job: dict[str, Any]) -> list[str]:
    states = job.get("_coverage_states")
    if isinstance(states, list) and states:
        return [s for s in states if s]
    if not job.get("is_remote") and job.get("state"):
        return [job["state"]]
    return []


def job_location_count(job: dict[str, Any]) -> int:
    n = job.get("_location_count")
    if isinstance(n, int) and n > 0:
        return n
    return 1 if (job.get("state") and not job.get("is_remote")) else 0


def is_specific_onsite(job: dict[str, Any]) -> bool:
    return (not job.get("is_remote")) and job_location_count(job) <= MEGA_LOCATION_COUNT and bool(job_coverage_states(job))


def places_needing_coverage(jobs: list[dict[str, Any]], minimum: int = MIN_JOBS_PER_PLACE) -> list[str]:
    """Places that do not yet have enough specific (non-mega) on-site jobs."""
    counts: dict[str, int] = {code: 0 for code in US_STATE_NAMES}
    for job in jobs:
        if not is_specific_onsite(job):
            continue
        for code in job_coverage_states(job):
            if code in counts:
                counts[code] += 1
    return [code for code, n in counts.items() if n < minimum]


def pin_job_to_state(job: dict[str, Any], code: str) -> None:
    by = job.get("_locations_by_state") or {}
    if isinstance(by, dict) and by.get(code):
        job["location"] = by[code]
    job["state"] = code
    job["is_remote"] = False


def strip_private_job_fields(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned = []
    for job in jobs:
        cleaned.append({k: v for k, v in job.items() if not str(k).startswith("_")})
    return cleaned


class _Strip(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in {"br", "p", "li", "div", "h1", "h2", "h3", "h4", "tr"}:
            self.parts.append(" ")


def strip_text(raw: str) -> str:
    if not raw:
        return ""
    p = _Strip()
    try:
        p.feed(raw)
        p.close()
        text = "".join(p.parts)
    except Exception:
        text = re.sub(r"<[^>]+>", " ", raw)
    text = htmlmod.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


ALLOWED_TAGS = {
    "p", "br", "ul", "ol", "li", "strong", "em", "b", "i", "u",
    "h2", "h3", "h4", "h5", "blockquote", "span", "a",
}


def sanitize_html(raw: str, limit: int = DESC_MAX) -> str:
    if not raw:
        return ""
    raw = re.sub(r"(?is)<(script|style|iframe|object|embed|form|svg|noscript)[^>]*>.*?</\1>", "", raw)
    raw = re.sub(r"(?is)on\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", raw)

    def _tag(m: re.Match) -> str:
        closing = m.group(1) or ""
        tag = (m.group(2) or "").lower()
        rest = m.group(3) or ""
        if tag not in ALLOWED_TAGS:
            return ""
        if closing:
            return f"</{tag}>"
        if tag == "br":
            return "<br>"
        if tag == "a":
            href = ""
            hm = re.search(r"href\s*=\s*([\"'])(.*?)\1", rest, re.I)
            if hm:
                href = hm.group(2).strip()
            if href.lower().startswith(("http://", "https://")):
                safe = htmlmod.escape(href, quote=True)
                return f'<a href="{safe}" rel="noopener" target="_blank">'
            return "<span>"
        return f"<{tag}>"

    cleaned = re.sub(r"<(/)?([a-zA-Z0-9]+)([^>]*)>", _tag, raw)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if len(cleaned) > limit:
        cut = cleaned[:limit]
        # avoid chopping mid-tag
        lt = cut.rfind("<")
        gt = cut.rfind(">")
        if lt > gt:
            cut = cut[:lt]
        cleaned = cut.rstrip() + "…"
    return cleaned


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_date(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 10_000_000_000:  # ms
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (OSError, OverflowError, ValueError):
            return None
    s = str(value).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        else:
            dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


def age_days(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0
    except ValueError:
        return None


def http_get(url: str, headers: dict[str, str] | None = None, retries: int = 2) -> tuple[int, str]:
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    if headers:
        h.update(headers)
    last_err = ""
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=h, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                body = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"
                return resp.status, body.decode(charset, errors="replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace") if e.fp else ""
            if e.code == 429 and attempt < retries:
                wait = 8 * (attempt + 1)
                ra = e.headers.get("Retry-After") if e.headers else None
                try:
                    wait = max(wait, int(ra))
                except (TypeError, ValueError):
                    pass
                print(f"  HTTP 429 for {url} — retry in {wait}s", flush=True)
                time.sleep(min(wait, 45))
                continue
            return e.code, body
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            return 0, last_err
    return 0, last_err


def get_json(url: str, headers: dict[str, str] | None = None) -> Any:
    status, body = http_get(url, headers=headers)
    if status != 200:
        raise RuntimeError(f"HTTP {status} for {url}: {body[:240]}")
    try:
        return json.loads(body)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Invalid JSON from {url}: {e}; start={body[:120]!r}") from e


def money(n: Any) -> str | None:
    try:
        v = float(str(n).replace(",", "").replace("$", "").strip())
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    if v >= 100:
        return f"${v:,.0f}"
    return f"${v:g}"


def format_range(lo: Any, hi: Any, period: str | None = None, currency: str | None = None) -> str | None:
    a = money(lo)
    b = money(hi)
    if not a and not b:
        return None
    if a and b and a != b:
        text = f"{a}–{b}"
    else:
        text = a or b or ""
    cur = (currency or "").upper()
    if cur and cur not in {"USD", "US$", "US"}:
        text = f"{text} {cur}"
    p = (period or "").lower()
    if p in {"hour", "hourly", "hr"}:
        text += "/hour"
    elif p in {"month", "monthly"}:
        text += "/month"
    elif p in {"week", "weekly"}:
        text += "/week"
    elif p in {"day", "daily"}:
        text += "/day"
    return text


def blob_lower(*parts: Any) -> str:
    return " ".join(str(p or "") for p in parts).lower()


def is_non_us_only(location: str) -> bool:
    loc = (location or "").lower().strip()
    if any(x in loc for x in NON_US_ONLY):
        # still allow if also mentions USA
        if any(x in loc for x in US_STRONG):
            return False
        return True
    return False


def is_us_eligible(location: str, extra: str = "") -> bool:
    text = blob_lower(location, extra)
    if is_non_us_only(location):
        return False
    if not text.strip():
        return True  # remote boards with empty location: keep
    if us_state(location):
        return True
    if any(x in text for x in US_POS):
        return True
    # bare "US"
    if re.search(r"\bus\b", text):
        return True
    return False


def is_remote(location: str, extra: str = "") -> bool:
    text = blob_lower(location, extra)
    return any(x in text for x in ("remote", "worldwide", "anywhere", "work from home", "wfh"))


def initials(name: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", name or "")
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def make_job(
    *,
    source: str,
    source_name: str,
    source_home: str,
    source_id: str,
    title: str,
    company: str,
    location: str,
    apply_url: str,
    salary_text: str | None,
    salary_estimated: bool = False,
    description_html: str = "",
    posted_at: str | None = None,
    expires_at: str | None = None,
    category: str = "",
) -> dict[str, Any] | None:
    title = (title or "").strip()
    company = (company or "").strip() or "Company not listed"
    apply_url = (apply_url or "").strip()
    if not title or not apply_url:
        return None
    if not apply_url.lower().startswith(("http://", "https://")):
        return None
    loc = (location or "").strip() or "Location not listed"
    desc_html = sanitize_html(description_html or "")
    desc_text = strip_text(desc_html or description_html or "")
    if not is_us_eligible(loc, desc_text[:400]):
        return None
    # drop expired
    if expires_at:
        try:
            exp = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if exp < datetime.now(timezone.utc):
                return None
        except ValueError:
            pass
    age = age_days(posted_at)
    if age is not None and age > MAX_AGE_DAYS:
        return None
    salary = (salary_text or "").strip() or None
    pay_listed = bool(salary)
    remote = is_remote(loc, title) or source in {"remotive", "remoteok", "jobicy", "himalayas"}
    if remote and "remote" not in loc.lower() and loc != "Location not listed":
        loc = f"{loc} · Remote"
    elif remote and loc == "Location not listed":
        loc = "Remote"
    excerpt = desc_text[:EXCERPT_MAX]
    if len(desc_text) > EXCERPT_MAX:
        excerpt = excerpt.rstrip() + "…"
    jid = f"{source}-{source_id}"
    jid = re.sub(r"[^a-zA-Z0-9._-]+", "-", jid).strip("-")[:80]
    return {
        "id": jid,
        "source": source,
        "source_name": source_name,
        "source_home": source_home,
        "title": title,
        "company": company,
        "company_initials": initials(company),
        "location": loc,
        "is_remote": remote,
        "state": "" if remote else us_state(loc),
        "country": "US",
        "salary_text": salary,
        "salary_estimated": bool(salary_estimated and pay_listed),
        "pay_listed": pay_listed,
        "description_html": desc_html,
        "excerpt": excerpt,
        "posted_at": posted_at,
        "expires_at": expires_at,
        "category": (category or "").strip(),
        "apply_url": apply_url,
        "apply_label": f"Apply on {source_name}",
        "attribution": f"Listed on {source_name}",
    }



def load_existing() -> dict:
    try:
        with open(OUT_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def hours_since(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
    except ValueError:
        return None


def jobs_from_source(payload: dict, source: str) -> list[dict[str, Any]]:
    return [j for j in (payload.get("jobs") or []) if j.get("source") == source]


def fetch_remotive() -> list[dict[str, Any]]:
    data = get_json("https://remotive.com/api/remote-jobs")
    jobs = data.get("jobs") or []
    out = []
    for j in jobs:
        job = make_job(
            source="remotive",
            source_name="Remotive",
            source_home="https://remotive.com",
            source_id=str(j.get("id") or j.get("url") or ""),
            title=j.get("title") or "",
            company=j.get("company_name") or "",
            location=j.get("candidate_required_location") or "Remote",
            apply_url=j.get("url") or "",
            salary_text=j.get("salary") or None,
            description_html=j.get("description") or "",
            posted_at=parse_date(j.get("publication_date")),
            category=j.get("category") or "",
        )
        if job:
            out.append(job)
    return out


def fetch_remoteok() -> list[dict[str, Any]]:
    data = get_json("https://remoteok.com/api")
    if not isinstance(data, list):
        raise RuntimeError("Remote OK API did not return a list")
    out = []
    for j in data:
        if not isinstance(j, dict) or "legal" in j or "position" not in j:
            continue
        salary = format_range(j.get("salary_min"), j.get("salary_max"))
        loc = j.get("location") or "Remote"
        job = make_job(
            source="remoteok",
            source_name="Remote OK",
            source_home="https://remoteok.com",
            source_id=str(j.get("id") or j.get("slug") or ""),
            title=j.get("position") or "",
            company=j.get("company") or "",
            location=loc,
            apply_url=j.get("url") or j.get("apply_url") or "",
            salary_text=salary,
            description_html=j.get("description") or "",
            posted_at=parse_date(j.get("date") or j.get("epoch")),
            category=", ".join(j.get("tags") or []) if isinstance(j.get("tags"), list) else "",
        )
        if job:
            out.append(job)
    return out


def fetch_jobicy() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cursor = None
    pages = 0
    max_pages = 4
    while pages < max_pages:
        params = {"count": "100", "geo": "usa"}
        if cursor:
            params["cursor"] = cursor
        url = "https://jobicy.com/api/jobs?" + urllib.parse.urlencode(params)
        data = get_json(url)
        jobs = data.get("jobs") or []
        for j in jobs:
            industries = j.get("jobIndustry")
            if isinstance(industries, list):
                cat = ", ".join(str(x) for x in industries)
            else:
                cat = str(industries or "")
            salary = format_range(
                j.get("salaryMin"),
                j.get("salaryMax"),
                j.get("salaryPeriod"),
                j.get("salaryCurrency"),
            )
            job = make_job(
                source="jobicy",
                source_name="Jobicy",
                source_home="https://jobicy.com",
                source_id=str(j.get("id") or j.get("jobSlug") or ""),
                title=j.get("jobTitle") or "",
                company=j.get("companyName") or "",
                location=j.get("jobGeo") or "Remote",
                apply_url=j.get("url") or "",
                salary_text=salary,
                description_html=j.get("jobDescription") or j.get("jobExcerpt") or "",
                posted_at=parse_date(j.get("pubDate")),
                category=cat,
            )
            if job:
                out.append(job)
        pages += 1
        cursor = data.get("nextCursor")
        if not cursor or not jobs:
            break
        time.sleep(0.4)
    return out


def _himalayas_ok(j: dict[str, Any]) -> bool:
    loc = j.get("locationRestrictions") or []
    if not loc:
        return True
    if not isinstance(loc, list):
        loc = [loc]
    joined = " ".join(str(x) for x in loc).lower()
    return any(x in joined for x in (
        "united states", "usa", "u.s.", "us", "america", "worldwide", "anywhere",
    )) or "US" in loc or "United States" in loc


def fetch_himalayas() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    def consume(url: str) -> list[dict[str, Any]]:
        data = get_json(url)
        found = []
        for j in data.get("jobs") or []:
            if not _himalayas_ok(j):
                continue
            loc_parts = j.get("locationRestrictions") or []
            if isinstance(loc_parts, list) and loc_parts:
                loc = ", ".join(str(x) for x in loc_parts)
            else:
                loc = "Remote · Worldwide"
            salary = format_range(
                j.get("minSalary"), j.get("maxSalary"),
                j.get("salaryPeriod"), j.get("currency"),
            )
            guid = str(j.get("guid") or "")
            sid = guid.rstrip("/").split("/")[-1] if guid else (j.get("title") or "job")
            # applicationLink must be used unchanged (includes utm_source=api)
            apply = (j.get("applicationLink") or guid or "").strip()
            job = make_job(
                source="himalayas",
                source_name="Himalayas",
                source_home="https://himalayas.app",
                source_id=sid,
                title=j.get("title") or "",
                company=j.get("companyName") or "",
                location=loc,
                apply_url=apply,
                salary_text=salary,
                description_html=j.get("description") or j.get("excerpt") or "",
                posted_at=parse_date(j.get("pubDate")),
                expires_at=parse_date(j.get("expiryDate")),
                category=", ".join(j.get("parentCategories") or j.get("categories") or [])
                if isinstance(j.get("parentCategories") or j.get("categories"), list) else "",
            )
            if job:
                found.append(job)
        return found, data

    # Recent US-open roles
    for page in range(1, 9):
        url = "https://himalayas.app/jobs/api/search?" + urllib.parse.urlencode(
            {"country": "US", "sort": "recent", "page": str(page)}
        )
        try:
            found, data = consume(url)
        except Exception as e:
            print(f"  Himalayas page {page} failed: {e}", flush=True)
            break
        out.extend(found)
        if not (data.get("jobs") or []):
            break
        time.sleep(0.35)
    # Prefer some with pay
    try:
        for page in range(1, 4):
            url = "https://himalayas.app/jobs/api/search?" + urllib.parse.urlencode(
                {"country": "US", "sort": "salaryDesc", "page": str(page)}
            )
            found, data = consume(url)
            out.extend(found)
            if not (data.get("jobs") or []):
                break
            time.sleep(0.35)
    except Exception as e:
        print(f"  Himalayas salary sort skipped: {e}", flush=True)
    return out


def nice_agency(name: str) -> str:
    """NYC Open Data agency names are upper case ("NYC HOUSING AUTHORITY"): title-case them sensibly."""
    out = []
    for i, w in enumerate(str(name).title().split()):
        lw = w.lower()
        if lw in ("nyc", "doe", "dcas", "nypd", "fdny", "hra", "dhs", "doitt", "dep", "dot", "doc", "dohmh", "nyu"):
            w = w.upper()
        elif lw == "dept":
            w = "Department"
        elif i and lw in ("of", "for", "and", "the", "on", "in", "to"):
            w = lw
        out.append(w)
    return " ".join(out)


def fetch_nyc_jobs() -> list[dict[str, Any]]:
    """NYC Jobs Postings from NYC Open Data (public dataset kpav-sd4t, free reuse under NYC Open Data terms)."""
    params = {"$limit": "600", "$order": "posting_date DESC", "posting_type": "External"}
    url = "https://data.cityofnewyork.us/resource/kpav-sd4t.json?" + urllib.parse.urlencode(params)
    rows = get_json(url) or []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in rows:
        jid = str(r.get("job_id") or "")
        if not jid or jid in seen:
            continue
        seen.add(jid)
        exp = None
        pu = r.get("post_until")
        if pu:
            try:
                exp = datetime.strptime(pu.title(), "%d-%b-%Y").replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
            except ValueError:
                exp = None
        freq = (r.get("salary_frequency") or "").lower()
        period = "hour" if "hour" in freq else ("day" if "daily" in freq else "year")
        salary = format_range(r.get("salary_range_from"), r.get("salary_range_to"), period, "USD")
        desc = "<p>" + htmlmod.escape(r.get("job_description") or "") + "</p>"
        if r.get("minimum_qual_requirements"):
            desc += "<h3>Minimum qualifications</h3><p>" + htmlmod.escape(r["minimum_qual_requirements"]) + "</p>"
        if r.get("preferred_skills"):
            desc += "<h3>Preferred skills</h3><p>" + htmlmod.escape(r["preferred_skills"]) + "</p>"
        job = make_job(
            source="nycjobs",
            source_name="NYC Jobs (NYC Open Data)",
            source_home="https://cityjobs.nyc.gov",
            source_id=jid,
            title=(r.get("business_title") or "").strip(),
            company=nice_agency(r.get("agency") or "City of New York"),
            location="New York, NY",
            apply_url=f"https://cityjobs.nyc.gov/job/{jid}",
            salary_text=salary,
            description_html=desc,
            posted_at=parse_date(r.get("posting_date")),
            expires_at=exp,
            category=r.get("job_category") or "",
        )
        if job:
            out.append(job)
    return out


def _usajobs_auth() -> tuple[dict[str, str], None] | tuple[None, str]:
    key = (os.environ.get("USAJOBS_API_KEY") or "").strip()
    email = (os.environ.get("USAJOBS_EMAIL") or "").strip()
    if not key or not email:
        return None, "USAJOBS skipped (USAJOBS_API_KEY / USAJOBS_EMAIL not set)"
    headers = {
        "Host": "data.usajobs.gov",
        "User-Agent": email,
        "Authorization-Key": key,
        "Accept": "application/json",
    }
    return headers, None


def job_from_usajobs_item(
    item: dict[str, Any],
    *,
    prefer_state: str | None = None,
    seen_ids: set[str] | None = None,
) -> dict[str, Any] | None:
    d = item.get("MatchedObjectDescriptor") or {}
    oid = str(item.get("MatchedObjectId") or d.get("PositionID") or "")
    if not oid or (seen_ids is not None and oid in seen_ids):
        return None
    rem = d.get("PositionRemuneration") or []
    salary = None
    if rem and isinstance(rem, list):
        r0 = rem[0] or {}
        salary = format_range(
            r0.get("MinimumRange"),
            r0.get("MaximumRange"),
            r0.get("RateIntervalCode") or r0.get("Description"),
        )
    apply_urls = d.get("ApplyURI") or []
    apply = ""
    if isinstance(apply_urls, list) and apply_urls:
        apply = apply_urls[0]
    apply = apply or d.get("PositionURI") or ""
    names, display = usajobs_duty_stations(d)
    states, remote_only = coverage_states_from_locations(names, display)
    loc, state = pin_location(names, display, prefer_state)
    # A per-state fill should not be stored as a nationwide remote listing.
    if prefer_state and prefer_state in states and not is_remote(loc):
        loc, state = locations_by_state(names)[prefer_state], prefer_state
        remote_only = False
    if remote_only and prefer_state:
        return None
    job = make_job(
        source="usajobs",
        source_name="USAJOBS",
        source_home="https://www.usajobs.gov",
        source_id=oid,
        title=d.get("PositionTitle") or "",
        company=d.get("OrganizationName") or d.get("DepartmentName") or "U.S. Government",
        location=loc or "United States",
        apply_url=apply,
        salary_text=salary,
        description_html=d.get("UserArea", {}).get("Details", {}).get("JobSummary")
        or d.get("QualificationSummary")
        or "",
        posted_at=parse_date(d.get("PublicationStartDate") or d.get("PositionStartDate")),
        expires_at=parse_date(d.get("ApplicationCloseDate") or d.get("PositionEndDate")),
    )
    if not job:
        return None
    if prefer_state and prefer_state in states and not is_remote(job["location"]):
        pin_job_to_state(job, prefer_state)
        job["location"] = locations_by_state(names)[prefer_state]
        job["is_remote"] = False
        job["state"] = prefer_state
    elif (not job.get("is_remote")) and state and not job.get("state"):
        job["state"] = state
        if loc:
            job["location"] = loc
    job["official_url"] = d.get("PositionURI") or apply
    job["_coverage_states"] = [] if job.get("is_remote") else states
    job["_location_count"] = len(names) or 1
    job["_locations_by_state"] = {} if job.get("is_remote") else locations_by_state(names)
    if seen_ids is not None:
        seen_ids.add(oid)
    return job


def _usajobs_search(headers: dict[str, str], params: dict[str, str], seen_ids: set[str], prefer_state: str | None = None) -> list[dict[str, Any]]:
    url = "https://data.usajobs.gov/api/search?" + urllib.parse.urlencode(params)
    try:
        data = get_json(url, headers=headers)
    except Exception as e:
        print(f"  USAJOBS query failed {params}: {e}", flush=True)
        return []
    items = ((data.get("SearchResult") or {}).get("SearchResultItems")) or []
    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        job = job_from_usajobs_item(item, prefer_state=prefer_state, seen_ids=seen_ids)
        if job:
            out.append(job)
    return out


def fetch_usajobs() -> list[dict[str, Any]]:
    headers, err = _usajobs_auth()
    if err or not headers:
        print(f"  {err}", flush=True)
        return []
    # Nationwide: newest announcements anywhere in the US, plus explicit passes so
    # Alaska, Hawaii, Puerto Rico, D.C. and the territories are always represented.
    queries = [{"ResultsPerPage": "500", "Page": str(p), "SortField": "opendate", "SortDirection": "Desc"} for p in (1, 2)]
    for place in ("Alaska", "Hawaii", "Puerto Rico", "Guam", "Virgin Islands", "American Samoa",
                  "Northern Mariana Islands", "District of Columbia"):
        queries.append({"LocationName": place, "ResultsPerPage": "100", "RemoteIndicator": "False"})
    out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for params in queries:
        batch = _usajobs_search(headers, params, seen_ids)
        print(f"  USAJOBS query kept {len(batch)} (unique so far {len(out)+len(batch)})", flush=True)
        out.extend(batch)
        time.sleep(0.4)
    return out


def _usajobs_oid(job: dict[str, Any]) -> str:
    jid = str(job.get("id") or "")
    if jid.startswith("usajobs-"):
        return jid[len("usajobs-"):]
    return str(job.get("source_id") or "")


def _enrich_existing_usajobs(existing: dict[str, Any], fresh: dict[str, Any], prefer_state: str | None) -> None:
    for key in ("_coverage_states", "_location_count", "_locations_by_state"):
        if fresh.get(key) is not None:
            existing[key] = fresh[key]
    if prefer_state and prefer_state in job_coverage_states(fresh):
        pin_job_to_state(existing, prefer_state)


def fetch_usajobs_for_places(codes: list[str], already: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Query USAJOBS for under-covered states/territories and pin duty stations there."""
    headers, err = _usajobs_auth()
    if err or not headers:
        if err:
            print(f"  {err}", flush=True)
        return []
    existing_by_oid: dict[str, dict[str, Any]] = {}
    for job in already or []:
        if job.get("source") != "usajobs":
            continue
        oid = _usajobs_oid(job)
        if oid:
            existing_by_oid[oid] = job
    seen_ids: set[str] = set()
    out: list[dict[str, Any]] = []
    for code in codes:
        name = US_STATE_NAMES.get(code)
        if not name:
            continue
        # State name plus hub cities/installations; semicolon-delimited is official.
        parts = [f"{name}, United States", name]
        parts.extend(STATE_HUBS.get(code) or [])
        loc = ";".join(dict.fromkeys(parts))
        params = {
            "LocationName": loc,
            "RemoteIndicator": "False",
            "ResultsPerPage": "100",
            "Page": "1",
        }
        url = "https://data.usajobs.gov/api/search?" + urllib.parse.urlencode(params)
        try:
            data = get_json(url, headers=headers)
        except Exception as e:
            print(f"  USAJOBS query failed {params}: {e}", flush=True)
            time.sleep(0.4)
            continue
        items = ((data.get("SearchResult") or {}).get("SearchResultItems")) or []
        added = 0
        pinned_existing = 0
        specific = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            d = item.get("MatchedObjectDescriptor") or {}
            oid = str(item.get("MatchedObjectId") or d.get("PositionID") or "")
            if not oid or oid in seen_ids:
                continue
            job = job_from_usajobs_item(item, prefer_state=code, seen_ids=None)
            if not job or code not in job_coverage_states(job):
                if job:
                    seen_ids.add(oid)
                continue
            seen_ids.add(oid)
            if is_specific_onsite(job) or (job_location_count(job) > MEGA_LOCATION_COUNT and code in job_coverage_states(job)):
                if is_specific_onsite(job) and code in job_coverage_states(job):
                    specific += 1
            if oid in existing_by_oid:
                _enrich_existing_usajobs(existing_by_oid[oid], job, code)
                pinned_existing += 1
                continue
            out.append(job)
            existing_by_oid[oid] = job
            added += 1
        print(
            f"  USAJOBS {code}: {added} new listings, {pinned_existing} existing pinned, "
            f"{specific} specific for this place",
            flush=True,
        )
        time.sleep(0.4)
    return out


def fetch_usajobs_for_cities(slugs: list[str], already: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Targeted USAJOBS queries for city landing pages that have fewer than CITY_RESERVE on-site jobs in the pool."""
    headers, err = _usajobs_auth()
    if err or not headers:
        return []
    have_oid = {_usajobs_oid(j) for j in already if j.get("source") == "usajobs"}
    out: list[dict[str, Any]] = []
    for slug in slugs:
        c = CITIES[slug]
        st_name = US_STATE_NAMES.get(c["state"], "")
        queries = [f"{c['name']}, {st_name}"]
        if slug == "new-york-city":
            queries = ["New York, New York"]
        added = 0
        for loc in queries:
            params = {"LocationName": loc, "RemoteIndicator": "False", "ResultsPerPage": "50", "Page": "1"}
            try:
                data = get_json("https://data.usajobs.gov/api/search?" + urllib.parse.urlencode(params), headers=headers)
            except Exception as e:
                print(f"  USAJOBS city query failed {loc}: {e}", flush=True)
                continue
            for item in ((data.get("SearchResult") or {}).get("SearchResultItems")) or []:
                if not isinstance(item, dict):
                    continue
                oid = str(item.get("MatchedObjectId") or "")
                if not oid or oid in have_oid:
                    continue
                job = job_from_usajobs_item(item, prefer_state=c["state"], seen_ids=None)
                if not job or c["state"] not in job_coverage_states(job):
                    continue
                pin_job_to_state(job, c["state"])
                if city_of(job) != slug:
                    continue
                have_oid.add(oid)
                out.append(job)
                added += 1
            time.sleep(0.4)
        print(f"  USAJOBS city {slug}: {added} new listings", flush=True)
    return out


def fetch_adzuna() -> list[dict[str, Any]]:
    app_id = (os.environ.get("ADZUNA_APP_ID") or "").strip()
    app_key = (os.environ.get("ADZUNA_APP_KEY") or "").strip()
    if not app_id or not app_key:
        return []
    # Only used if keys are present. Predicted salaries must be labeled.
    # Commercial organisations need a written licence after the trial.
    print("  Adzuna keys present — fetching (label predicted salaries; licence required after trial)", flush=True)
    out: list[dict[str, Any]] = []
    queries = [
        {"what": "", "where": "United States", "results_per_page": 50},
    ]
    for q in queries:
        params = {
            "app_id": app_id,
            "app_key": app_key,
            "results_per_page": str(q["results_per_page"]),
            "where": q["where"],
            "what": q["what"],
            "content-type": "application/json",
        }
        url = "https://api.adzuna.com/v1/api/jobs/us/search/1?" + urllib.parse.urlencode(params)
        try:
            data = get_json(url)
        except Exception as e:
            print(f"  Adzuna query failed {q}: {e}", flush=True)
            continue
        for j in data.get("results") or []:
            predicted = False
            salary = format_range(j.get("salary_min"), j.get("salary_max"))
            # Adzuna Jobsworth / predicted
            if j.get("salary_is_predicted") in (1, "1", True, "true"):
                predicted = True
            loc_obj = j.get("location") or {}
            loc = loc_obj.get("display_name") if isinstance(loc_obj, dict) else ""
            job = make_job(
                source="adzuna",
                source_name="Adzuna",
                source_home="https://www.adzuna.com",
                source_id=str(j.get("id") or ""),
                title=j.get("title") or "",
                company=(j.get("company") or {}).get("display_name") if isinstance(j.get("company"), dict) else "",
                location=loc or "United States",
                apply_url=j.get("redirect_url") or j.get("adref") or "",
                salary_text=salary,
                salary_estimated=predicted,
                description_html=j.get("description") or "",
                posted_at=parse_date(j.get("created")),
                category=(j.get("category") or {}).get("label") if isinstance(j.get("category"), dict) else "",
            )
            if job:
                out.append(job)
        time.sleep(0.4)
    return out


# ---------------------------------------------------------------------------
# Jooble (REST API, free key, 100 requests/day). Listings are treated like the other aggregated sources:
# link only to the Jooble link Jooble returns, label "via Jooble" plus the original source when given, no JobPosting
# markup, noindex,follow job pages, text kept as given (only whitespace/HTML cleaned), pay only when Jooble gives it.
# The key comes from the JOOBLE_API_KEY environment variable only and is never printed or written anywhere.
# Budget: the key is limited to 100 requests/day. We spend at most JOOBLE_DAILY_CAP in any rolling 24 hours
# (tracked on the /data volume so restarts cannot reset it) and JOOBLE_PER_RUN per refresh, rotating through
# all 56 places plus a few high-demand searches, oldest cached result first. Results are cached between refreshes.
# ---------------------------------------------------------------------------
JOOBLE_DAILY_CAP = int(os.environ.get("JOOBLE_DAILY_CAP") or 80)
JOOBLE_PER_RUN = int(os.environ.get("JOOBLE_PER_RUN") or 20)
JOOBLE_MIN_AGE_HOURS = 11.0  # a cached search is not re-requested sooner than this
JOOBLE_RESULTS = 50
JOOBLE_STATE_PATH = os.environ.get("JOOBLE_STATE_PATH", "/data/jooble_state.json")
# A bare state name can match a city instead ("Washington" -> D.C., "Oregon" -> Oregon, OH, "Wyoming" -> Wyoming, MI).
JOOBLE_LOCATION_NAMES = {"DC": "Washington, DC", "VI": "U.S. Virgin Islands", "WA": "Washington State", "OR": "Oregon State",
                         "DE": "Delaware State", "WY": "Wyoming State"}
JOOBLE_NATIONAL = [  # high-demand searches across the whole country
    ("registered nurse", "United States"),
    ("truck driver", "United States"),
    ("warehouse", "United States"),
    ("customer service", "United States"),
]
JOOBLE_KEEP = ("title", "location", "snippet", "salary", "source", "type", "link", "company", "updated", "id")


def jooble_plan() -> list[tuple[str, dict[str, Any]]]:
    plan: list[tuple[str, dict[str, Any]]] = []
    for code, name in US_STATE_NAMES.items():
        plan.append((f"place:{code}", {"keywords": "", "location": JOOBLE_LOCATION_NAMES.get(code, name), "ResultOnPage": JOOBLE_RESULTS}))
    for kw, loc in JOOBLE_NATIONAL:
        plan.append((f"search:{kw}", {"keywords": kw, "location": loc, "ResultOnPage": JOOBLE_RESULTS}))
    return plan


def jooble_load_state(path: str) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
        if isinstance(st, dict):
            return st
    except Exception:
        pass
    return {}


def jooble_save_state(path: str, state: dict[str, Any]) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def jooble_request(key: str, body: dict[str, Any]) -> tuple[int, Any]:
    """One POST to Jooble. Never prints or returns the URL (it contains the key). Returns (http_status, parsed_json_or_None)."""
    req = urllib.request.Request(
        "https://jooble.org/api/" + key,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": UA},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode(resp.headers.get_content_charset() or "utf-8", errors="replace")
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception as e:
        print(f"  Jooble request error: {type(e).__name__}", flush=True)
        return 0, None


def jooble_clean_snippet(raw: str) -> str:
    s = (raw or "").replace("\xa0", " ")
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return ""
    if not re.search(r"</?[a-zA-Z]", s):
        s = htmlmod.escape(htmlmod.unescape(s), quote=False)
    return "<p>" + s + "</p>"


def job_from_jooble(j: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(j, dict):
        return None
    jid = str(j.get("id") or "").strip()
    if not jid:
        return None
    updated = re.sub(r"(\.\d{1,6})\d*", r"\1", str(j.get("updated") or ""))
    job = make_job(
        source="jooble",
        source_name="Jooble",
        source_home="https://jooble.org",
        source_id=jid,
        title=strip_text(str(j.get("title") or "")),
        company=strip_text(str(j.get("company") or "")),
        location=strip_text(str(j.get("location") or "")),
        apply_url=str(j.get("link") or ""),  # exactly the Jooble link Jooble returned
        salary_text=strip_text(str(j.get("salary") or "")) or None,  # pay only when Jooble gives it
        description_html=jooble_clean_snippet(str(j.get("snippet") or "")),
        posted_at=parse_date(updated),
        category="",
    )
    if not job:
        return None
    if not job["is_remote"] and not job["state"]:
        return None  # cannot place it in a state/territory
    orig = strip_text(str(j.get("source") or ""))
    job["apply_label"] = "Apply via Jooble"
    job["attribution"] = "Listed via Jooble" + (f" (original source: {orig})" if orig else "")
    job["via"] = "Jooble"
    if orig:
        job["original_source"] = orig
    if strip_text(str(j.get("type") or "")):
        job["employment_type"] = strip_text(str(j.get("type")))
    return job


def fetch_jooble() -> list[dict[str, Any]]:
    key = (os.environ.get("JOOBLE_API_KEY") or "").strip()
    if not key:
        return []
    path = JOOBLE_STATE_PATH
    can_persist = os.path.isdir(os.path.dirname(path) or ".")
    state = jooble_load_state(path) if can_persist else {}
    now = time.time()
    reqs = [t for t in (state.get("requests") or []) if isinstance(t, (int, float)) and now - t < 86400]
    cache: dict[str, Any] = state.get("queries") if isinstance(state.get("queries"), dict) else {}
    plan = jooble_plan()
    names = {k for k, _ in plan}
    cache = {k: v for k, v in cache.items() if k in names}
    budget = min(JOOBLE_PER_RUN, JOOBLE_DAILY_CAP - len(reqs)) if can_persist else 0
    if not can_persist:
        print("  Jooble: no persistent state directory, so no new requests (cached listings only)", flush=True)
    due = []
    for idx, (qk, body) in enumerate(plan):
        at = (cache.get(qk) or {}).get("at")
        age_h = (now - at) / 3600.0 if isinstance(at, (int, float)) else None
        if age_h is None or age_h >= JOOBLE_MIN_AGE_HOURS:
            due.append((-1.0 if age_h is None else at, idx, qk, body))
    due.sort(key=lambda x: (x[0], x[1]))  # never fetched first, then oldest
    used = 0
    for _, _, qk, body in due[: max(0, budget)]:
        reqs.append(time.time())
        used += 1
        status, data = jooble_request(key, body)
        if status == 200 and isinstance(data, dict) and isinstance(data.get("jobs"), list):
            cache[qk] = {
                "at": time.time(),
                "total": int(data.get("totalCount") or 0),
                "jobs": [{k: j.get(k) for k in JOOBLE_KEEP} for j in data["jobs"] if isinstance(j, dict)],
            }
        else:
            print(f"  Jooble query {qk} failed (HTTP {status})", flush=True)
        if can_persist:
            jooble_save_state(path, {"requests": reqs, "queries": cache})
        if status in (401, 403, 429):  # bad key / over limit: stop spending requests
            print(f"  Jooble returned HTTP {status}; stopping for this refresh", flush=True)
            break
        time.sleep(0.6)
    print(f"  Jooble: {used} requests this refresh, {len(reqs)} in the last 24h (cap {JOOBLE_DAILY_CAP}/day), "
          f"{sum(1 for k in cache)} of {len(plan)} searches cached", flush=True)
    out: list[dict[str, Any]] = []
    for qk, _ in plan:
        for raw in (cache.get(qk) or {}).get("jobs") or []:
            job = job_from_jooble(raw)
            if job:
                out.append(job)
    return out


def dedupe(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen_id: set[str] = set()
    seen_key: set[str] = set()
    out = []
    for j in jobs:
        jid = j.get("id") or ""
        if jid in seen_id:
            continue
        key = re.sub(r"\s+", " ", f"{j.get('company','').lower()}|{j.get('title','').lower()}").strip()
        if j.get("source") == "jooble":  # staffing/chain employers post the same title in many places
            key += "|" + re.sub(r"\s+", " ", (j.get("location") or "").lower()).strip()
        url_key = re.sub(r"[?#].*$", "", (j.get("apply_url") or "").lower())
        if key in seen_key or (url_key and url_key in seen_key):
            continue
        seen_id.add(jid)
        seen_key.add(key)
        if url_key:
            seen_key.add(url_key)
        out.append(j)
    return out


def sort_jobs(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def key(j: dict[str, Any]) -> tuple:
        posted = j.get("posted_at") or ""
        return (
            0 if j.get("pay_listed") else 1,
            0 if posted else 1,
            # newest first
            "".join(c if c.isdigit() else "" for c in posted[::-1]) and -1
            or 0,
            posted == "" and "0" or posted,
        )
    # posted newest first among same pay/on-site rank
    return sorted(
        jobs,
        key=lambda j: (
            0 if j.get("pay_listed") else 1,
            0 if j.get("is_remote") else 1,
            -(
                datetime.fromisoformat(j["posted_at"].replace("Z", "+00:00")).timestamp()
                if j.get("posted_at")
                else 0
            ),
        ),
    )


def reserve_onsite_coverage(jobs: list[dict[str, Any]], chosen: list[dict[str, Any]], seen: set[str], limit: int, per_place: int = MIN_JOBS_PER_PLACE) -> None:
    """Reserve on-site jobs for every state/territory a source actually has, pinning the location."""

    def take_for(job: dict[str, Any], code: str) -> bool:
        jid = job.get("id") or ""
        if not jid or jid in seen or len(chosen) >= limit:
            return False
        pin_job_to_state(job, code)
        seen.add(jid)
        chosen.append(job)
        return True

    # Specific (few-location) listings first; megajobs only if a place still has none.
    specific: dict[str, list[dict[str, Any]]] = {code: [] for code in US_STATE_NAMES}
    mega: dict[str, list[dict[str, Any]]] = {code: [] for code in US_STATE_NAMES}
    for job in jobs:
        if job.get("is_remote"):
            continue
        nlocs = job_location_count(job)
        for code in job_coverage_states(job):
            if code not in US_STATE_NAMES:
                continue
            if nlocs <= MEGA_LOCATION_COUNT:
                specific[code].append(job)
            else:
                mega[code].append(job)
    for bucket in (specific, mega):
        for code, lst in bucket.items():
            lst.sort(key=lambda j: (job_location_count(j), 0 if j.get("pay_listed") else 1))

    # Specific listings first, fewest already covered first. Megajobs only
    # fill places that still have none, so a 400-location announcement is not
    # spent on a state that already has local jobs.
    order = sorted(US_STATE_NAMES, key=lambda c: (len(specific[c]), c))
    taken_count: dict[str, int] = {code: 0 for code in US_STATE_NAMES}
    for code in order:
        for job in specific[code]:
            if taken_count[code] >= per_place or len(chosen) >= limit:
                break
            if take_for(job, code):
                taken_count[code] += 1
    mega_order = sorted(US_STATE_NAMES, key=lambda c: (taken_count[c], c))
    for code in mega_order:
        if taken_count[code] > 0:
            continue
        for job in mega[code]:
            if taken_count[code] >= per_place or len(chosen) >= limit:
                break
            if take_for(job, code):
                taken_count[code] += 1


# Share of the feed each source may take, so one source (USAJOBS fills the 56-place coverage) cannot crowd the rest out.
# Quotas are applied after the per-place and per-city on-site reservations. Sources with fewer listings than their
# quota simply leave the slots to the final fill. USAJOBS is capped at USAJOBS_MAX_SHARE of the feed when other sources can fill it.
SOURCE_QUOTAS = {"nycjobs": 80, "himalayas": 95, "jobicy": 60, "remoteok": 40, "remotive": 20, "adzuna": 40, "jooble": 110}
JOOBLE_PER_PLACE = 2  # on-site Jooble jobs reserved for each state/territory (when Jooble has them)
USAJOBS_MAX_SHARE = 0.40
CITY_RESERVE = 5  # on-site jobs reserved for each city that has a landing page (see cities.py)


def reserve_city_coverage(jobs: list[dict[str, Any]], chosen: list[dict[str, Any]], seen: set[str], limit: int,
                          usajobs_cap: int, per_city: int = CITY_RESERVE) -> None:
    """Keep a few on-site jobs for every city landing page (cities.py) so each page has real listings."""
    by_city: dict[str, list[dict[str, Any]]] = {}
    for j in jobs:
        slug = city_of(j)
        if slug:
            by_city.setdefault(slug, []).append(j)
    have = {slug: sum(1 for c in chosen if city_of(c) == slug) for slug in CITIES}
    for slug in sorted(CITIES, key=lambda s: (have[s], s)):
        for j in by_city.get(slug, []):
            if have[slug] >= per_city or len(chosen) >= limit:
                break
            jid = j.get("id") or ""
            if not jid or jid in seen:
                continue
            if j.get("source") == "usajobs" and sum(1 for c in chosen if c.get("source") == "usajobs") >= usajobs_cap:
                continue
            seen.add(jid)
            chosen.append(j)
            have[slug] += 1


def reserve_source_per_place(jobs: list[dict[str, Any]], chosen: list[dict[str, Any]], seen: set[str], limit: int,
                             source: str, per_place: int, max_total: int = 10**9) -> None:
    """Spread one source across the map: up to per_place of its on-site jobs for every state/territory (pay-listed, newest first)."""
    have: dict[str, int] = {}
    for c in chosen:
        if c.get("source") == source and not c.get("is_remote"):
            have[c.get("state") or ""] = have.get(c.get("state") or "", 0) + 1
    for j in jobs:  # already sorted: pay listed first, then newest
        if len(chosen) >= limit or sum(have.values()) >= max_total:
            break
        if j.get("source") != source or j.get("is_remote") or not j.get("state"):
            continue
        jid = j.get("id") or ""
        if not jid or jid in seen or have.get(j["state"], 0) >= per_place:
            continue
        seen.add(jid)
        chosen.append(j)
        have[j["state"]] = have.get(j["state"], 0) + 1


def truncate_prefer_pay(jobs: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Pick the feed: 3 on-site jobs for each of the 56 places, a few for each city page, a quota per source, then fill."""
    chosen: list[dict[str, Any]] = []
    seen: set[str] = set()

    def take(j: dict[str, Any]) -> bool:
        jid = j.get("id") or ""
        if jid and jid not in seen and len(chosen) < limit:
            seen.add(jid)
            chosen.append(j)
            return True
        return False

    def n_src(src: str) -> int:
        return sum(1 for c in chosen if c.get("source") == src)

    # Always run reservation so multi-location announcements get pinned to a real state,
    # even when the feed is already under the cap.
    reserve_onsite_coverage(jobs, chosen, seen, limit if len(jobs) > limit else len(jobs) + len(US_STATE_NAMES), MIN_JOBS_PER_PLACE)
    usajobs_cap = int(limit * USAJOBS_MAX_SHARE)
    reserve_city_coverage(jobs, chosen, seen, limit, usajobs_cap)
    reserve_source_per_place(jobs, chosen, seen, limit, "jooble", JOOBLE_PER_PLACE, SOURCE_QUOTAS["jooble"])
    if len(jobs) <= limit:
        for j in jobs:
            take(j)
        return chosen

    # Per-source quotas (jobs arrive sorted: pay listed first, then newest).
    for src, quota in SOURCE_QUOTAS.items():
        for j in jobs:
            if n_src(src) >= quota:
                break
            if j.get("source") == src:
                take(j)
    # Fill: leftover slots go round-robin across the non-USAJOBS sources (newest, pay-listed first),
    # then USAJOBS up to its cap, then anything left.
    queues: dict[str, list[dict[str, Any]]] = {}
    for j in jobs:
        if j.get("source") not in ("usajobs", "jooble") and (j.get("id") or "") not in seen:
            queues.setdefault(j.get("source") or "other", []).append(j)
    while len(chosen) < limit and any(queues.values()):
        for q in queues.values():
            while q and not take(q[0]):
                q.pop(0)
            if q:
                q.pop(0)
    for j in jobs:
        if len(chosen) >= limit:
            break
        if j.get("source") == "usajobs" and n_src("usajobs") < usajobs_cap:
            take(j)
    for j in jobs:
        if len(chosen) >= limit:
            break
        take(j)
    return chosen


def main() -> int:
    print(f"YupHired job refresh starting at {now_iso()}", flush=True)
    collected: list[dict[str, Any]] = []
    errors: list[str] = []
    used: list[str] = []

    existing = load_existing()
    fetched_at = dict(existing.get("source_fetched_at") or {})

    fetchers = [
        ("Remotive", fetch_remotive, 6.0),  # official API: no more than 4 fetches/day
        ("Remote OK", fetch_remoteok, 0),
        ("Jobicy", fetch_jobicy, 0),
        ("Himalayas", fetch_himalayas, 0),
        ("NYC Jobs", fetch_nyc_jobs, 0),
        ("USAJOBS", fetch_usajobs, 0),
        ("Adzuna", fetch_adzuna, 0),
        ("Jooble", fetch_jooble, 0),
    ]
    counts: dict[str, int] = {}
    source_key = {
        "Remotive": "remotive",
        "Remote OK": "remoteok",
        "Jobicy": "jobicy",
        "Himalayas": "himalayas",
        "NYC Jobs": "nycjobs",
        "USAJOBS": "usajobs",
        "Adzuna": "adzuna",
        "Jooble": "jooble",
    }
    for name, fn, min_hours in fetchers:
        key = source_key[name]
        age = hours_since(fetched_at.get(key))
        if min_hours and age is not None and age < min_hours:
            reused = jobs_from_source(existing, key)
            counts[name] = len(reused)
            print(
                f"Skipping {name} (last fetch {age:.1f}h ago; minimum {min_hours}h). "
                f"Reusing {len(reused)} cached listings.",
                flush=True,
            )
            if reused:
                used.append(name)
                collected.extend(reused)
            continue
        try:
            print(f"Fetching {name}…", flush=True)
            batch = fn()
            if not batch and key == "jooble" and os.environ.get("JOOBLE_API_KEY"):
                batch = jobs_from_source(existing, key)  # nothing cached on this machine: keep the listings already published
            counts[name] = len(batch)
            fetched_at[key] = now_iso()
            print(f"  {name}: {len(batch)} kept after US/expiry filters", flush=True)
            if batch:
                used.append(name)
                collected.extend(batch)
        except Exception as e:
            counts[name] = 0
            msg = f"{name}: {e}"
            errors.append(msg)
            print(f"  ERROR {msg}", flush=True)
            traceback.print_exc()
            reused = jobs_from_source(existing, key)
            if reused:
                print(f"  Reusing {len(reused)} cached {name} listings after error", flush=True)
                used.append(name)
                collected.extend(reused)

    needed = places_needing_coverage(collected, MIN_JOBS_PER_PLACE)
    if needed:
        print(
            f"USAJOBS coverage fill for {len(needed)} under-covered places: {', '.join(needed)}",
            flush=True,
        )
        extra = fetch_usajobs_for_places(needed, already=collected)
        counts["USAJOBS"] = (counts.get("USAJOBS") or 0) + len(extra)
        if extra:
            collected.extend(extra)
            if "USAJOBS" not in used:
                used.append("USAJOBS")
            print(f"  USAJOBS coverage fill: {len(extra)} additional listings kept", flush=True)

    short = [slug for slug in CITIES
             if sum(1 for j in collected if city_of(j) == slug) < CITY_RESERVE]
    if short:
        print(f"USAJOBS city fill for {len(short)} city pages with few jobs: {', '.join(short)}", flush=True)
        try:
            extra_c = fetch_usajobs_for_cities(short, collected)
        except Exception as e:  # never lose the whole refresh over the optional city fill
            print(f"  USAJOBS city fill failed: {e}", flush=True)
            extra_c = []
        if extra_c:
            collected.extend(extra_c)
            counts["USAJOBS"] = (counts.get("USAJOBS") or 0) + len(extra_c)
            if "USAJOBS" not in used:
                used.append("USAJOBS")

    jobs = strip_private_job_fields(truncate_prefer_pay(sort_jobs(dedupe(collected)), MAX_JOBS))
    payload = {
        "generated_at": now_iso(),
        "refresh_hours": 6,
        "count": len(jobs),
        "sources_used": used,
        "source_counts_before_dedupe": counts,
        "errors": errors,
        "source_fetched_at": fetched_at,
        "attribution": (
            "Listings are provided by their original sources. "
            "Each job links to the source apply page. "
            "YupHired does not control third-party listings."
        ),
        "jobs": jobs,
    }

    out = OUT_PATH
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    os.replace(tmp, out)
    size = os.path.getsize(out)
    paid = sum(1 for j in jobs if j.get("pay_listed"))
    states = sorted({j["state"] for j in jobs if j.get("state") and not j.get("is_remote")})
    remote = sum(1 for j in jobs if j.get("is_remote"))
    print(
        f"Wrote {len(jobs)} jobs ({paid} with pay, {remote} remote, {len(jobs)-remote} on-site in {len(states)} states/territories) "
        f"to {out} ({size} bytes)",
        flush=True,
    )
    if not jobs:
        print("WARNING: no jobs written", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
