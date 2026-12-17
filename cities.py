#!/usr/bin/env python3
"""City landing pages: which cities get a /jobs-in/<slug>/ page and how a job's location text maps to one.

Shared by seo_pages.py (page generation) and refresh_jobs.py (reserving a few on-site jobs per city
so the pages have real listings). A city page is only indexable when it has at least MIN_CITY_JOBS
live on-site jobs; below that it is written with noindex,follow and left out of sitemap.xml.
"""
from __future__ import annotations

import re
from typing import Any

MIN_CITY_JOBS = 3

# slug: (display name, state code, regex on the job's location text, short search label)
# Order matters only for display. "label" is the phrase searchers use ("jobs nyc").
CITIES: dict[str, dict[str, str]] = {
    "new-york-city": {"name": "New York City", "state": "NY", "label": "NYC",
                      "rx": r"^(new york, (ny|new york)\b|brooklyn\b|bronx\b|queens\b|manhattan\b|staten island\b|kings, new york)"},
    "philadelphia": {"name": "Philadelphia", "state": "PA", "label": "Philadelphia", "rx": r"\bphiladelphia\b"},
    "pittsburgh": {"name": "Pittsburgh", "state": "PA", "label": "Pittsburgh", "rx": r"\bpittsburgh\b"},
    "newark": {"name": "Newark", "state": "NJ", "label": "Newark", "rx": r"\bnewark, (new jersey|nj)\b"},
    "seattle": {"name": "Seattle", "state": "WA", "label": "Seattle", "rx": r"\bseattle\b"},
    "louisville": {"name": "Louisville", "state": "KY", "label": "Louisville", "rx": r"\blouisville, (kentucky|ky)\b"},
    "lexington": {"name": "Lexington", "state": "KY", "label": "Lexington", "rx": r"\blexington, (kentucky|ky)\b"},
    "birmingham": {"name": "Birmingham", "state": "AL", "label": "Birmingham", "rx": r"\bbirmingham, (alabama|al)\b"},
    "huntsville": {"name": "Huntsville", "state": "AL", "label": "Huntsville", "rx": r"\bhuntsville\b|\bredstone arsenal\b"},
    "montgomery": {"name": "Montgomery", "state": "AL", "label": "Montgomery", "rx": r"\bmontgomery, (alabama|al)\b|\bmaxwell afb\b"},
    "cheyenne": {"name": "Cheyenne", "state": "WY", "label": "Cheyenne", "rx": r"\bcheyenne\b|\bwarren afb\b"},
    "los-angeles": {"name": "Los Angeles", "state": "CA", "label": "Los Angeles", "rx": r"\blos angeles\b"},
    "san-diego": {"name": "San Diego", "state": "CA", "label": "San Diego", "rx": r"\bsan diego\b"},
    "chicago": {"name": "Chicago", "state": "IL", "label": "Chicago", "rx": r"\bchicago\b"},
    "houston": {"name": "Houston", "state": "TX", "label": "Houston", "rx": r"\bhouston\b"},
    "atlanta": {"name": "Atlanta", "state": "GA", "label": "Atlanta", "rx": r"\batlanta\b"},
}
_RX = {s: re.compile(c["rx"], re.I) for s, c in CITIES.items()}


def city_path(slug: str) -> str:
    return "/jobs-in/%s/" % slug


def city_of(job: dict[str, Any]) -> str:
    """Slug of the target city this on-site job is in, or ''."""
    if job.get("is_remote"):
        return ""
    loc = str(job.get("location") or "")
    st = job.get("state") or ""
    for slug, c in CITIES.items():
        if c["state"] == st and _RX[slug].search(loc):
            return slug
    return ""
