"""YupHired employer side: employer accounts, direct job postings, moderation,
on-site applications, the 14-day reply tracker, YupHired badge (Verified check from reply record),
Founding Employer program, server-rendered direct job pages and sitemap.xml.

Stdlib only. Imported by api_server.py; reuses accounts.py sessions/helpers.
Never log resume text, notes, emails or tokens.
"""
from __future__ import annotations

import hmac
import html
import json
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse, quote

import accounts as A

DAY = 86400
REPLY_DAYS = 14
BADGE_MIN_APPS = 5
BADGE_RATE = 0.90
FOUNDING_CAP = 25
FOUNDING_DAYS = 90
JOB_DAYS = 60
MAX_RESUME = 40_000
MAX_NOTE = 2_000
SITE = "https://yuphired.com"
STATUSES = {
    "reviewing": "Reviewing",
    "interview": "Interview",
    "not_moving_forward": "Not moving forward",
    "hired": "Hired",
}
WORK_TYPES = {"onsite": "On-site", "hybrid": "Hybrid", "remote": "Remote"}
EMP_TYPES = {"FULL_TIME": "Full-time", "PART_TIME": "Part-time", "CONTRACTOR": "Contract",
             "TEMPORARY": "Temporary", "INTERN": "Internship"}
US_STATES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR GU VI AS MP".split())
US_NAMES = {"alabama":"AL","alaska":"AK","arizona":"AZ","arkansas":"AR","california":"CA","colorado":"CO","connecticut":"CT","delaware":"DE","district of columbia":"DC","florida":"FL","georgia":"GA","hawaii":"HI","idaho":"ID","illinois":"IL","indiana":"IN","iowa":"IA","kansas":"KS","kentucky":"KY","louisiana":"LA","maine":"ME","maryland":"MD","massachusetts":"MA","michigan":"MI","minnesota":"MN","mississippi":"MS","missouri":"MO","montana":"MT","nebraska":"NE","nevada":"NV","new hampshire":"NH","new jersey":"NJ","new mexico":"NM","new york":"NY","north carolina":"NC","north dakota":"ND","ohio":"OH","oklahoma":"OK","oregon":"OR","pennsylvania":"PA","rhode island":"RI","south carolina":"SC","south dakota":"SD","tennessee":"TN","texas":"TX","utah":"UT","vermont":"VT","virginia":"VA","washington":"WA","west virginia":"WV","wisconsin":"WI","wyoming":"WY","puerto rico":"PR","guam":"GU","u.s. virgin islands":"VI","american samoa":"AS","northern mariana islands":"MP","washington dc":"DC","virgin islands":"VI","usvi":"VI"}


def us_state_of(location: str) -> str:
    """Return the USPS code for a US state/DC/territory in a location string, else ."""
    s = (location or "").strip()
    low = re.sub(r"\s+", " ", s.lower())
    if low in US_NAMES:
        return US_NAMES[low]
    m = re.search(r"(?:^|,)\s*([A-Za-z]{2})\s*(?:\d{5})?\s*$", s)
    if m and m.group(1).upper() in US_STATES:
        return m.group(1).upper()
    for name in sorted(US_NAMES, key=len, reverse=True):
        if re.search(r"(^|[^a-z])" + re.escape(name) + r"([^a-z]|$)", low):
            return US_NAMES[name]
    if re.search(r"\b(usa|u\.s\.a?\.?|united states)\b", low):
        return "US"
    return ""


def site_root() -> str:
    return (os.environ.get("SERVE_STATIC") or "/usr/share/nginx/html").rstrip("/")


def init_schema(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    if "role" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'seeker'")
    ecols = {r[1] for r in conn.execute("PRAGMA table_info(employers)")}
    if ecols and "guarantee_signed" not in ecols:
        conn.execute("ALTER TABLE employers ADD COLUMN guarantee_signed INTEGER NOT NULL DEFAULT 0")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS employers (
          user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
          slug TEXT NOT NULL UNIQUE,
          company TEXT NOT NULL,
          website TEXT,
          location TEXT NOT NULL,
          contact_name TEXT NOT NULL,
          is_dfw INTEGER NOT NULL DEFAULT 0,
          trusted INTEGER NOT NULL DEFAULT 0,
          founding_requested INTEGER NOT NULL DEFAULT 0,
          founding INTEGER NOT NULL DEFAULT 0,
          founding_at INTEGER,
          founding_until INTEGER,
          created_at INTEGER NOT NULL,
          guarantee_signed INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS direct_jobs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          employer_id INTEGER NOT NULL REFERENCES employers(user_id) ON DELETE CASCADE,
          title TEXT NOT NULL,
          city TEXT, state TEXT,
          work_type TEXT NOT NULL,
          employment_type TEXT NOT NULL,
          pay_min REAL NOT NULL, pay_max REAL NOT NULL, pay_period TEXT NOT NULL,
          about TEXT NOT NULL,
          required TEXT NOT NULL,
          preferred TEXT NOT NULL DEFAULT '',
          apply_mode TEXT NOT NULL,
          apply_url TEXT,
          status TEXT NOT NULL,
          reject_reason TEXT,
          created_at INTEGER NOT NULL,
          approved_at INTEGER,
          closes_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS guarantees (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          company TEXT NOT NULL,
          contact_name TEXT NOT NULL,
          title TEXT NOT NULL,
          email TEXT NOT NULL,
          website TEXT,
          commitments TEXT NOT NULL,
          signature TEXT NOT NULL,
          sign_date TEXT NOT NULL,
          version TEXT NOT NULL,
          employer_id INTEGER,
          is_test INTEGER NOT NULL DEFAULT 0,
          ip_hash TEXT,
          created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS employer_optins (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          email TEXT NOT NULL UNIQUE,
          name TEXT,
          company TEXT,
          source TEXT NOT NULL,
          consent_text TEXT NOT NULL,
          consent_version TEXT NOT NULL,
          ip TEXT,
          created_at INTEGER NOT NULL,
          last_submitted_at INTEGER NOT NULL,
          submit_count INTEGER NOT NULL DEFAULT 1,
          unsubscribed_at INTEGER
        );
        CREATE INDEX IF NOT EXISTS direct_jobs_emp ON direct_jobs(employer_id);
        CREATE INDEX IF NOT EXISTS direct_jobs_status ON direct_jobs(status);
        CREATE TABLE IF NOT EXISTS applications (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          job_id INTEGER NOT NULL REFERENCES direct_jobs(id) ON DELETE CASCADE,
          seeker_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          resume_text TEXT NOT NULL,
          resume_name TEXT,
          note TEXT,
          status TEXT NOT NULL DEFAULT 'new',
          applied_ts INTEGER NOT NULL,
          first_response_ts INTEGER,
          status_updated_ts INTEGER,
          UNIQUE(job_id, seeker_id)
        );
        CREATE INDEX IF NOT EXISTS applications_job ON applications(job_id);
        CREATE INDEX IF NOT EXISTS applications_seeker ON applications(seeker_id);
        """
    )


# ---------- small helpers ----------
def iso(ts: int | None) -> str | None:
    if not ts:
        return None
    return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean(v: Any, max_len: int, multiline: bool = False) -> str:
    if not isinstance(v, str):
        return ""
    v = v.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    v = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", v)
    if not multiline:
        v = re.sub(r"\s+", " ", v)
    else:
        v = re.sub(r"\n{3,}", "\n\n", v)
    return v.strip()[:max_len]


def clean_url(v: Any) -> str:
    s = clean(v, 500)
    if not s:
        return ""
    if not re.match(r"^https?://", s, re.I):
        s = "https://" + s
    try:
        p = urlparse(s)
    except Exception:
        return ""
    if p.scheme not in ("http", "https") or not p.netloc or "." not in p.netloc or " " in s:
        return ""
    return s


def slugify(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s[:60] or "job"


def initials(name: str) -> str:
    parts = [p for p in re.split(r"[^A-Za-z0-9]+", name or "") if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[1][0]).upper()


def lines(text: str) -> list[str]:
    out = []
    for ln in (text or "").split("\n"):
        ln = re.sub(r"^\s*(?:[-*•·]|\d+[.)])\s*", "", ln).strip()
        if ln:
            out.append(ln)
    return out


def money(v: float) -> str:
    return ("$%s" % format(int(round(v)), ",")) if v >= 1000 or float(v).is_integer() else ("$%.2f" % v)


def salary_text(j: sqlite3.Row) -> str:
    unit = "/hr" if j["pay_period"] == "hour" else "/yr"
    lo, hi = j["pay_min"], j["pay_max"]
    if lo == hi:
        return money(lo) + unit
    return money(lo) + "–" + money(hi) + unit


def location_text(j: sqlite3.Row) -> str:
    place = ", ".join([x for x in (j["city"], j["state"]) if x])
    if j["work_type"] == "remote":
        return "Remote (US)" + (" · based in " + place if place else "")
    if j["work_type"] == "hybrid":
        return place + " · Hybrid"
    return place


def job_slug_id(j: sqlite3.Row) -> str:
    return "yh-%d" % j["id"]


def job_path(j: sqlite3.Row) -> str:
    return "/jobs/yh-%d-%s" % (j["id"], slugify(j["title"]))


def description_html(j: sqlite3.Row) -> str:
    def paras(t: str) -> str:
        return "".join("<p>%s</p>" % html.escape(p).replace("\n", "<br>") for p in re.split(r"\n\s*\n", t) if p.strip())
    out = "<h3>About the role</h3>" + paras(j["about"])
    req = lines(j["required"])
    pref = lines(j["preferred"])
    if req:
        out += "<h3>Required qualifications</h3><ul>" + "".join("<li>%s</li>" % html.escape(x) for x in req) + "</ul>"
    if pref:
        out += "<h3>Preferred qualifications</h3><ul>" + "".join("<li>%s</li>" % html.escape(x) for x in pref) + "</ul>"
    return out


# ---------- reply metrics, badge, founding ----------
def response_stats(conn: sqlite3.Connection, employer_id: int, now: int | None = None) -> dict[str, Any]:
    now = now or A.now_ts()
    rows = conn.execute(
        "SELECT a.applied_ts, a.first_response_ts FROM applications a JOIN direct_jobs j ON j.id=a.job_id WHERE j.employer_id=?",
        (employer_id,),
    ).fetchall()
    return compute_stats([(r["applied_ts"], r["first_response_ts"]) for r in rows], now)


def compute_stats(apps: list[tuple[int, int | None]], now: int) -> dict[str, Any]:
    """apps: (applied_ts, first_response_ts or None). An application counts toward the
    rate once it was answered or once its 14-day window has passed."""
    window = REPLY_DAYS * DAY
    resolved = on_time = overdue = waiting = 0
    days: list[float] = []
    for applied, first in apps:
        if first:
            resolved += 1
            days.append((first - applied) / DAY)
            if first - applied <= window:
                on_time += 1
        elif now - applied > window:
            resolved += 1
            overdue += 1
        else:
            waiting += 1
    rate = (on_time / resolved) if resolved else None
    if resolved < BADGE_MIN_APPS:
        badge = "new"
    elif on_time >= BADGE_RATE * resolved - 1e-9:
        badge = "verified"
    else:
        badge = "none"
    days.sort()
    median = None
    if days:
        m = len(days) // 2
        median = days[m] if len(days) % 2 else (days[m - 1] + days[m]) / 2
    return {
        "applications": len(apps), "counted": resolved, "answered_on_time": on_time,
        "overdue_unanswered": overdue, "waiting_within_window": waiting,
        "on_time_rate": round(rate * 100) if rate is not None else None,
        "median_days_to_first_update": round(median, 1) if median is not None else None,
        "badge": badge, "badge_min_apps": BADGE_MIN_APPS, "badge_rate_pct": int(BADGE_RATE * 100),
    }


def founding_counts(conn: sqlite3.Connection) -> dict[str, int]:
    taken = conn.execute("SELECT COUNT(*) FROM employers WHERE founding=1").fetchone()[0]
    return {"cap": FOUNDING_CAP, "taken": taken, "left": max(0, FOUNDING_CAP - taken)}


def employer_public(conn: sqlite3.Connection, e: sqlite3.Row, now: int | None = None) -> dict[str, Any]:
    now = now or A.now_ts()
    st = response_stats(conn, e["user_id"], now)
    return {
        "slug": e["slug"], "company": e["company"], "website": e["website"] or "",
        "location": e["location"], "initials": initials(e["company"]),
        "founding": bool(e["founding"]),
        "guarantee_signed": bool(e["guarantee_signed"]),
        "founding_free_until": iso(e["founding_until"]) if e["founding"] else None,
        "badge": st["badge"], "stats": st, "profile_url": "/company.html?e=" + quote(e["slug"]),
    }


def job_public(conn: sqlite3.Connection, j: sqlite3.Row, e: sqlite3.Row, emp_pub: dict[str, Any] | None = None) -> dict[str, Any]:
    emp_pub = emp_pub or employer_public(conn, e)
    desc = description_html(j)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", desc)).strip()
    loc = location_text(j)
    return {
        "id": job_slug_id(j), "direct": True, "source": "yuphired", "source_name": "YupHired",
        "source_home": SITE, "title": j["title"], "company": e["company"], "company_initials": initials(e["company"]),
        "location": loc, "is_remote": j["work_type"] == "remote", "state": j["state"] or "", "country": "US",
        "work_type": j["work_type"], "employment_type": EMP_TYPES.get(j["employment_type"], ""),
        "salary_text": salary_text(j), "salary_estimated": False, "pay_listed": True,
        "pay_min": j["pay_min"], "pay_max": j["pay_max"], "pay_period": j["pay_period"],
        "description_html": desc, "excerpt": text[:280],
        "required": lines(j["required"]), "preferred": lines(j["preferred"]),
        "posted_at": iso(j["approved_at"] or j["created_at"]), "expires_at": iso(j["closes_at"]),
        "category": "", "apply_mode": j["apply_mode"],
        "apply_url": (SITE + job_path(j) + "#apply") if j["apply_mode"] == "yuphired" else (j["apply_url"] or ""),
        "apply_label": "Click now to apply on YupHired" if j["apply_mode"] == "yuphired" else "Click now to apply on employer site",
        "url": job_path(j), "attribution": "Posted directly on YupHired", "employer": emp_pub,
        "reply_standard": j["apply_mode"] == "yuphired",
    }


def live_jobs(conn: sqlite3.Connection, now: int | None = None) -> list[dict[str, Any]]:
    now = now or A.now_ts()
    rows = conn.execute(
        "SELECT * FROM direct_jobs WHERE status='live' AND (closes_at IS NULL OR closes_at>?) ORDER BY approved_at DESC, id DESC LIMIT 500",
        (now,),
    ).fetchall()
    cache: dict[int, tuple[sqlite3.Row, dict[str, Any]]] = {}
    out = []
    for j in rows:
        if j["employer_id"] not in cache:
            e = conn.execute("SELECT * FROM employers WHERE user_id=?", (j["employer_id"],)).fetchone()
            if not e:
                continue
            cache[j["employer_id"]] = (e, employer_public(conn, e, now))
        e, ep = cache[j["employer_id"]]
        out.append(job_public(conn, j, e, ep))
    return out


def parse_job_id(s: str) -> int | None:
    m = re.match(r"^yh-(\d{1,9})(?:-[a-z0-9-]*)?$", s or "")
    return int(m.group(1)) if m else None


# ---------- request plumbing ----------
def need_role(h: Any, conn: sqlite3.Connection, role: str) -> sqlite3.Row | None:
    u = A.user_from_request(conn, h)
    if not u:
        A.err(h, 401, "auth", "Please sign in.")
        return None
    if (u["role"] or "seeker") != role:
        if role == "employer":
            A.err(h, 403, "role", "This is a job seeker account. Employer tools need a separate employer account.")
        else:
            A.err(h, 403, "role", "Employer accounts can't apply to jobs. Sign in with a job seeker account to apply.")
        return None
    return u


def admin_ok(h: Any, ip: str, rate_hit: Any) -> bool:
    expected = (os.environ.get("ADMIN_TOKEN") or "").strip()
    if len(expected) < 24:
        A.err(h, 404, "not_found", "Not found.")
        return False
    ok, _ = rate_hit("ad2:" + ip, 120, 600)
    if not ok:
        A.too_many(h)
        return False
    hdr = h.headers.get("Authorization") or ""
    given = hdr[7:].strip() if hdr.lower().startswith("bearer ") else ""
    if not given or not hmac.compare_digest(given.encode(), expected.encode()):
        A.err(h, 401, "auth", "Unauthorized.")
        return False
    return True


ADMIN_ROUTES = re.compile(r"^/api/admin/(jobs|employers|guarantees|employer-optins|test)(/.*|\.csv)?$")


def handle(h: Any, method: str, route: str, rate_hit: Any) -> bool:
    if route == "/sitemap.xml" and method in ("GET", "HEAD"):
        sitemap(h)
        return True
    if route.startswith("/jobs/") and method in ("GET", "HEAD"):
        job_page(h, route[len("/jobs/"):])
        return True
    is_admin = bool(ADMIN_ROUTES.match(route))
    if not (route.startswith("/api/employer") or route.startswith("/api/jobs") or route == "/api/applications"
            or route.startswith("/api/public/") or route == "/api/guarantee" or route == "/api/employer-updates" or is_admin):
        return False
    ip = A.client_ip(h)
    mutating = method in ("POST", "PUT", "DELETE")
    if mutating and not A.same_origin_ok(h):
        A.err(h, 403, "csrf", "That request was blocked. Reload the page and try again.")
        return True
    if is_admin:
        if admin_ok(h, ip, rate_hit):
            admin(h, method, route)
        return True
    m = None
    if route == "/api/employer/signup" and method == "POST":
        employer_signup(h, ip, rate_hit)
    elif route == "/api/employer/me" and method in ("GET", "HEAD"):
        employer_me(h)
    elif route == "/api/employer/profile" and method == "POST":
        employer_profile(h)
    elif route == "/api/employer/jobs" and method in ("GET", "HEAD"):
        employer_jobs(h)
    elif route == "/api/employer/jobs" and method == "POST":
        employer_post(h, rate_hit)
    elif (m := re.match(r"^/api/employer/jobs/(\d+)/(close|reopen)$", route)) and method == "POST":
        employer_job_state(h, int(m.group(1)), m.group(2))
    elif (m := re.match(r"^/api/employer/jobs/(\d+)/applicants$", route)) and method in ("GET", "HEAD"):
        employer_applicants(h, int(m.group(1)))
    elif (m := re.match(r"^/api/employer/applications/(\d+)/status$", route)) and method == "POST":
        employer_set_status(h, int(m.group(1)))
    elif route == "/api/jobs/direct" and method in ("GET", "HEAD"):
        public_jobs(h)
    elif (m := re.match(r"^/api/jobs/direct/(yh-\d+)$", route)) and method in ("GET", "HEAD"):
        public_job(h, m.group(1))
    elif (m := re.match(r"^/api/jobs/(yh-\d+)/apply$", route)) and method == "POST":
        seeker_apply(h, m.group(1), rate_hit)
    elif (m := re.match(r"^/api/jobs/(yh-\d+)/my-application$", route)) and method in ("GET", "HEAD"):
        seeker_one(h, m.group(1))
    elif route == "/api/applications" and method in ("GET", "HEAD"):
        seeker_list(h)
    elif route == "/api/guarantee" and method == "POST":
        guarantee_submit(h, ip, rate_hit)
    elif route == "/api/employer-updates" and method == "POST":
        optin_submit(h, ip, rate_hit)
    elif route == "/api/public/founding" and method in ("GET", "HEAD"):
        public_founding(h)
    elif route == "/api/public/employer" and method in ("GET", "HEAD"):
        public_employer(h)
    else:
        A.err(h, 404, "not_found", "Not found.")
    return True


def qs_get(h: Any, key: str) -> str:
    from urllib.parse import parse_qs
    q = urlparse(h.path).query
    return (parse_qs(q).get(key) or [""])[0]


# ---------- employer accounts ----------
def read_profile(body: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    company = clean(body.get("company"), 120)
    website = clean_url(body.get("company_website"))
    location = clean(body.get("location"), 120)
    contact = clean(body.get("contact_name"), 120)
    if len(company) < 2:
        return None, "Enter your company name."
    if body.get("company_website") and not website:
        return None, "Enter a valid company website, like https://example.com."
    if not website:
        return None, "Enter your company website so job seekers can check you out."
    if len(location) < 2:
        return None, "Enter your company location (city and state)."
    if len(contact) < 2:
        return None, "Enter a contact name."
    return {"company": company, "website": website, "location": location, "contact_name": contact,
            "is_dfw": 1 if us_state_of(location) else 0}, ""


def employer_signup(h: Any, ip: str, rate_hit: Any) -> None:
    ok, _ = rate_hit("su:" + ip, int(os.environ.get("SIGNUP_IP_LIMIT") or 8), 3600)
    ok2, _ = rate_hit("su:all", 300, 3600)
    if not ok or not ok2:
        return A.too_many(h)
    body = h.read_json()
    if body.get("website"):  # honeypot
        return A.respond(h, 200, {"ok": True, "user": {"email": "", "role": "employer"}})
    email = A.normalize_email(body.get("email"))
    password = body.get("password")
    if not email:
        return A.err(h, 400, "email", "Enter a valid work email address.")
    problem = A.password_problem(password, email)
    if problem:
        return A.err(h, 400, "password", problem)
    prof, msg = read_profile(body)
    if not prof:
        return A.err(h, 400, "profile", msg)
    if body.get("accept_terms") is not True:
        return A.err(h, 400, "terms", "Please agree to the Terms and Privacy Policy, including the 14-day reply standard.")
    opt_in = body.get("marketing_opt_in") is True
    founding_req = 1 if body.get("founding_request") is True else 0
    pw_hash = A.hash_password(password)
    conn = A.connect()
    try:
        t = A.now_iso()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                "INSERT INTO users(email,pw_hash,created_at,last_login_at,unsub_token,role) VALUES(?,?,?,?,?, 'employer')",
                (email, pw_hash, t, t, A.secrets.token_urlsafe(24)),
            )
            uid = cur.lastrowid
            slug = slugify(prof["company"])[:50] + "-" + str(uid)
            conn.execute(
                "INSERT INTO employers(user_id,slug,company,website,location,contact_name,is_dfw,founding_requested,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (uid, slug, prof["company"], prof["website"], prof["location"], prof["contact_name"], prof["is_dfw"], founding_req, A.now_ts()),
            )
            conn.execute("COMMIT")
        except sqlite3.IntegrityError:
            conn.execute("ROLLBACK")
            return A.err(h, 409, "exists", "An account with that email already exists. Sign in instead, or use a different work email.")
        if opt_in:
            A.set_marketing(conn, uid, True, "employer_signup_form")
        token = A.create_session(conn, uid)
        u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        A.log("employer signup ok founding_req=%s" % founding_req)
        A.respond(h, 201, {"ok": True, "user": A.public_user(u)}, cookie=A.cookie_header(token, A.SESSION_TTL))
    finally:
        conn.close()


def employer_row(conn: sqlite3.Connection, uid: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM employers WHERE user_id=?", (uid,)).fetchone()


def employer_me(h: Any) -> None:
    conn = A.connect()
    try:
        u = need_role(h, conn, "employer")
        if not u:
            return
        e = employer_row(conn, u["id"])
        if not e:
            return A.err(h, 404, "not_found", "Employer profile not found.")
        pub = employer_public(conn, e)
        pub.update({
            "contact_name": e["contact_name"], "email": u["email"], "trusted": bool(e["trusted"]),
            "is_us": bool(e["is_dfw"]), "founding_requested": bool(e["founding_requested"]),
        })
        A.respond(h, 200, {"ok": True, "employer": pub, "founding_program": founding_counts(conn)})
    finally:
        conn.close()


def employer_profile(h: Any) -> None:
    conn = A.connect()
    try:
        u = need_role(h, conn, "employer")
        if not u:
            return
        prof, msg = read_profile(h.read_json())
        if not prof:
            return A.err(h, 400, "profile", msg)
        conn.execute("UPDATE employers SET company=?, website=?, location=?, contact_name=?, is_dfw=? WHERE user_id=?",
                     (prof["company"], prof["website"], prof["location"], prof["contact_name"], prof["is_dfw"], u["id"]))
        A.respond(h, 200, {"ok": True, "message": "Company profile saved."})
    finally:
        conn.close()


# ---------- YupHired Guarantee of Service ----------
GUARANTEE_VERSION = "2026-12-05"
GUARANTEE_ITEMS = {
    "respond_14": "respond to every applicant within 14 days of receiving the application",
    "pay": "show honest pay (a real range) on every job we post",
    "accurate": "keep our listings honest and accurate",
    "close_loop": "close the loop with applicants when a role is filled or closed",
}


def guarantee_submit(h: Any, ip: str, rate_hit: Any) -> None:
    ok, _ = rate_hit("gua:" + ip, 5, 3600)
    if not ok:
        return A.too_many(h)
    b = h.read_json()
    company = clean(b.get("company"), 120)
    contact = clean(b.get("contact_name"), 100)
    title = clean(b.get("title"), 100)
    email = clean(b.get("email"), 200).lower()
    website = clean_url(b.get("website")) if clean(b.get("website"), 500) else ""
    sig = clean(b.get("signature"), 120)
    date = clean(b.get("sign_date"), 10)
    picked = b.get("commitments")
    if not (company and contact and title and sig):
        return A.err(h, 400, "bad_request", "Please fill in company, contact name, title and your typed signature.")
    if not re.match(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$", email):
        return A.err(h, 400, "bad_request", "Please enter a valid work email.")
    if clean(b.get("website"), 500) and not website:
        return A.err(h, 400, "bad_request", "That website address doesn't look right.")
    if not isinstance(picked, list) or set(x for x in picked if isinstance(x, str)) != set(GUARANTEE_ITEMS):
        return A.err(h, 400, "bad_request", "Please agree to all four commitments to take the Guarantee.")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if sig.lower().replace(" ", "") != contact.lower().replace(" ", ""):
        return A.err(h, 400, "bad_request", "Your typed signature must match the contact name.")
    if b.get("agree") is not True:
        return A.err(h, 400, "bad_request", "Please confirm you are authorized to sign for your organization.")
    is_test = 1 if company.upper().startswith("QA TEST") else 0
    conn = A.connect()
    try:
        emp_id = None
        u = A.user_from_request(conn, h)
        if u and (u["role"] or "seeker") == "employer" and employer_row(conn, u["id"]):
            emp_id = u["id"]
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "INSERT INTO guarantees (company, contact_name, title, email, website, commitments, signature, sign_date, version, employer_id, is_test, ip_hash, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (company, contact, title, email, website, json.dumps(sorted(GUARANTEE_ITEMS)), sig, date, GUARANTEE_VERSION,
             emp_id, is_test, A.email_hash(ip) if hasattr(A, "email_hash") else None, A.now_ts()))
        if emp_id and not is_test:
            conn.execute("UPDATE employers SET guarantee_signed=1 WHERE user_id=?", (emp_id,))
        conn.execute("COMMIT")
        A.log("guarantee on file id=%s linked=%s" % (cur.lastrowid, bool(emp_id)))
        A.respond(h, 201, {"ok": True, "id": cur.lastrowid, "linked": bool(emp_id and not is_test),
                           "message": "Your signed Guarantee is on file." if emp_id else "Your signed Guarantee is on file. We will match it to your employer account before the badge appears."})
    finally:
        conn.close()



# ---------- employer updates opt-in (marketing list, consent-based) ----------
OPTIN_VERSION = "2026-12-04"
OPTIN_CONSENT_TEXT = "Yes, email me employer updates from YupHired. I can unsubscribe at any time."
OPTIN_SOURCES = {"employer", "guarantee", "employer-benefits"}
OPTIN_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def optin_submit(h: Any, ip: str, rate_hit: Any) -> None:
    ok, _ = rate_hit("opt:" + ip, 15, 3600)
    if not ok:
        return A.too_many(h)
    ok, _ = rate_hit("opt:all", 300, 3600)
    if not ok:
        return A.too_many(h)
    b = h.read_json()
    # Honeypot: real people never see or fill this field. Pretend success, store nothing.
    if clean(b.get("hp"), 200):
        return A.respond(h, 200, {"ok": True, "message": "Thanks! You're on the list."})
    email = clean(b.get("email"), 200).lower()
    name = clean(b.get("name"), 100)
    company = clean(b.get("company"), 120)
    source = clean(b.get("source"), 40).lower()
    if source not in OPTIN_SOURCES:
        source = "other"
    if not OPTIN_EMAIL_RE.match(email) or ".." in email:
        return A.err(h, 400, "bad_request", "Please enter a valid email address.")
    if b.get("consent") is not True:
        return A.err(h, 400, "consent_required", "Please tick the box to say it's OK to email you. We only write to people who opt in.")
    now = A.now_ts()
    conn = A.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT id, name, company, unsubscribed_at FROM employer_optins WHERE email=?", (email,)).fetchone()
        if row:
            # Dedupe: one row per address. A fresh opt-in re-subscribes someone who left; fill blanks only.
            conn.execute(
                "UPDATE employer_optins SET name=COALESCE(NULLIF(name,''),?), company=COALESCE(NULLIF(company,''),?), "
                "last_submitted_at=?, submit_count=submit_count+1, unsubscribed_at=NULL WHERE id=?",
                (name, company, now, row["id"]))
            conn.execute("COMMIT")
            A.log("employer optin duplicate id=%s" % row["id"])
            return A.respond(h, 200, {"ok": True, "duplicate": True, "message": "You're already on the list. Thanks!"})
        cur = conn.execute(
            "INSERT INTO employer_optins (email, name, company, source, consent_text, consent_version, ip, created_at, last_submitted_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (email, name, company, source, OPTIN_CONSENT_TEXT, OPTIN_VERSION, ip, now, now))
        conn.execute("COMMIT")
        A.log("employer optin stored id=%s source=%s" % (cur.lastrowid, source))
        A.respond(h, 201, {"ok": True, "duplicate": False, "message": "Thanks! You're on the list. We'll only send employer updates, and every email has an unsubscribe link."})
    finally:
        conn.close()


def optin_csv(rows: list[sqlite3.Row]) -> str:
    import csv, io
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["email", "name", "company", "source", "consented_at_utc", "consent_version", "ip"])
    for r in rows:
        def safe(v: Any) -> str:
            v = "" if v is None else str(v)
            return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v  # neutralise spreadsheet formulas
        w.writerow([safe(r["email"]), safe(r["name"]), safe(r["company"]), r["source"], iso(r["created_at"]), r["consent_version"], r["ip"] or ""])
    return out.getvalue()


# ---------- postings ----------
def read_job(body: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    title = clean(body.get("title"), 120)
    city = clean(body.get("city"), 80)
    state = clean(body.get("state"), 2).upper()
    work_type = body.get("work_type") if body.get("work_type") in WORK_TYPES else ""
    emp_type = body.get("employment_type") if body.get("employment_type") in EMP_TYPES else ""
    period = body.get("pay_period") if body.get("pay_period") in ("year", "hour") else ""
    about = clean(body.get("about"), 8000, True)
    required = clean(body.get("required"), 4000, True)
    preferred = clean(body.get("preferred"), 4000, True)
    mode = body.get("apply_mode") if body.get("apply_mode") in ("yuphired", "external") else ""
    apply_url = clean_url(body.get("apply_url")) if mode == "external" else ""
    try:
        lo = float(body.get("pay_min"))
        hi = float(body.get("pay_max"))
    except (TypeError, ValueError):
        lo = hi = -1
    if len(title) < 3:
        return None, "Enter a job title."
    if not work_type:
        return None, "Choose on-site, hybrid or remote."
    if work_type != "remote" and (len(city) < 2 or state not in US_STATES):
        return None, "Enter the city and choose the state or territory for this job."
    if state and state not in US_STATES:
        return None, "Choose a U.S. state or territory."
    if not emp_type:
        return None, "Choose the employment type."
    if not period:
        return None, "Pay range is required. Choose per hour or per year."
    if lo <= 0 or hi <= 0:
        return None, "Pay range is required. Enter a minimum and a maximum."
    if hi < lo:
        return None, "The maximum pay must be at least the minimum."
    if period == "hour" and not (7.25 <= lo <= 1000 and hi <= 1000):
        return None, "Hourly pay must be between $7.25 and $1,000."
    if period == "year" and not (15000 <= lo <= 5_000_000 and hi <= 5_000_000):
        return None, "Yearly pay must be at least $15,000. Use per hour for hourly roles."
    if hi > lo * 3:
        return None, "That pay range is too wide. Keep the maximum within 3 times the minimum so the range is meaningful."
    if len(about) < 100:
        return None, "Describe the role in at least 100 characters."
    if not lines(required):
        return None, "List at least one required qualification (one per line)."
    if len(lines(required)) > 30 or len(lines(preferred)) > 30:
        return None, "Keep each qualification list to 30 lines or fewer."
    if not mode:
        return None, "Choose how candidates apply."
    if mode == "external" and not apply_url:
        return None, "Enter a valid apply URL (https://…)."
    return {"title": title, "city": city, "state": state, "work_type": work_type, "employment_type": emp_type,
            "pay_min": round(lo, 2), "pay_max": round(hi, 2), "pay_period": period, "about": about,
            "required": required, "preferred": preferred, "apply_mode": mode, "apply_url": apply_url}, ""


def employer_post(h: Any, rate_hit: Any) -> None:
    conn = A.connect()
    try:
        u = need_role(h, conn, "employer")
        if not u:
            return
        ok, _ = rate_hit("post:%d" % u["id"], 10, 86400)
        if not ok:
            return A.too_many(h, "You've reached today's posting limit (10). Try again tomorrow.")
        body = h.read_json()
        if body.get("fax"):  # honeypot: pretend success, store nothing
            return A.respond(h, 201, {"ok": True, "status": "pending", "message": "Thanks! Your job was submitted for review."})
        job, msg = read_job(body)
        if not job:
            return A.err(h, 400, "job", msg)
        e = employer_row(conn, u["id"])
        if not e:
            return A.err(h, 404, "not_found", "Employer profile not found.")
        t = A.now_ts()
        status = "live" if e["trusted"] else "pending"
        cur = conn.execute(
            "INSERT INTO direct_jobs(employer_id,title,city,state,work_type,employment_type,pay_min,pay_max,pay_period,about,required,preferred,apply_mode,apply_url,status,created_at,approved_at,closes_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (u["id"], job["title"], job["city"], job["state"], job["work_type"], job["employment_type"], job["pay_min"], job["pay_max"],
             job["pay_period"], job["about"], job["required"], job["preferred"], job["apply_mode"], job["apply_url"], status, t,
             t if status == "live" else None, (t + JOB_DAYS * DAY) if status == "live" else None),
        )
        A.log("job posted status=%s" % status)
        if status == "live":
            seo_kick()
        msg = ("Your job is live." if status == "live" else
               "Thanks! Your job is pending review. New employers' first posts are checked by YupHired before they go live, usually within one business day.")
        A.respond(h, 201, {"ok": True, "id": "yh-%d" % cur.lastrowid, "status": status, "message": msg})
    finally:
        conn.close()


def own_job(conn: sqlite3.Connection, uid: int, job_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM direct_jobs WHERE id=? AND employer_id=?", (job_id, uid)).fetchone()


def app_view(a: sqlite3.Row, now: int) -> dict[str, Any]:
    days = max(0, int((now - a["applied_ts"]) // DAY))
    answered = bool(a["first_response_ts"])
    overdue = (not answered) and (now - a["applied_ts"] > REPLY_DAYS * DAY)
    late_answer = answered and (a["first_response_ts"] - a["applied_ts"] > REPLY_DAYS * DAY)
    reply_due = a["applied_ts"] + REPLY_DAYS * DAY
    return {
        "id": a["id"], "status": a["status"], "status_label": STATUSES.get(a["status"], "Not answered yet"),
        "applied_at": iso(a["applied_ts"]), "days_since_applied": days, "answered": answered,
        "first_update_at": iso(a["first_response_ts"]), "reply_due_at": iso(reply_due),
        "days_left": max(0, REPLY_DAYS - days) if not answered else None,
        "overdue": overdue, "answered_late": late_answer,
    }


def employer_jobs(h: Any) -> None:
    conn = A.connect()
    try:
        u = need_role(h, conn, "employer")
        if not u:
            return
        now = A.now_ts()
        e = employer_row(conn, u["id"])
        out = []
        for j in conn.execute("SELECT * FROM direct_jobs WHERE employer_id=? ORDER BY id DESC", (u["id"],)):
            apps = conn.execute("SELECT * FROM applications WHERE job_id=?", (j["id"],)).fetchall()
            views = [app_view(a, now) for a in apps]
            d = job_public(conn, j, e)
            d.update({
                "num_id": j["id"], "status": j["status"], "reject_reason": j["reject_reason"],
                "created_at": iso(j["created_at"]),
                "expired": bool(j["closes_at"] and j["closes_at"] <= now and j["status"] == "live"),
                "applicants": len(views), "unanswered": sum(1 for v in views if not v["answered"]),
                "overdue": sum(1 for v in views if v["overdue"]),
            })
            out.append(d)
        A.respond(h, 200, {"ok": True, "jobs": out})
    finally:
        conn.close()


def employer_job_state(h: Any, job_id: int, action: str) -> None:
    conn = A.connect()
    try:
        u = need_role(h, conn, "employer")
        if not u:
            return
        j = own_job(conn, u["id"], job_id)
        if not j:
            return A.err(h, 404, "not_found", "Job not found.")
        t = A.now_ts()
        if action == "close":
            if j["status"] not in ("live", "pending"):
                return A.err(h, 400, "state", "Only live or pending jobs can be closed.")
            conn.execute("UPDATE direct_jobs SET status='closed' WHERE id=?", (job_id,))
            seo_kick()
            return A.respond(h, 200, {"ok": True, "message": "Job closed. Applicants already in your list still need a status update."})
        if j["status"] != "closed" or not j["approved_at"]:
            return A.err(h, 400, "state", "Only a previously approved, closed job can be reopened.")
        conn.execute("UPDATE direct_jobs SET status='live', closes_at=? WHERE id=?", (t + JOB_DAYS * DAY, job_id))
        seo_kick()
        A.respond(h, 200, {"ok": True, "message": "Job reopened for 60 days."})
    finally:
        conn.close()


def employer_applicants(h: Any, job_id: int) -> None:
    conn = A.connect()
    try:
        u = need_role(h, conn, "employer")
        if not u:
            return
        j = own_job(conn, u["id"], job_id)
        if not j:
            return A.err(h, 404, "not_found", "Job not found.")
        now = A.now_ts()
        out = []
        for a in conn.execute(
            "SELECT a.*, s.email AS seeker_email FROM applications a JOIN users s ON s.id=a.seeker_id WHERE a.job_id=? ORDER BY a.applied_ts ASC",
            (job_id,),
        ):
            v = app_view(a, now)
            v.update({"email": a["seeker_email"], "resume_text": a["resume_text"], "resume_name": a["resume_name"] or "", "note": a["note"] or ""})
            out.append(v)
        A.respond(h, 200, {"ok": True, "job": {"id": "yh-%d" % j["id"], "title": j["title"]}, "applicants": out})
    finally:
        conn.close()


def employer_set_status(h: Any, app_id: int) -> None:
    conn = A.connect()
    try:
        u = need_role(h, conn, "employer")
        if not u:
            return
        status = h.read_json().get("status")
        if status not in STATUSES:
            return A.err(h, 400, "status", "Choose Reviewing, Interview, Not moving forward or Hired.")
        a = conn.execute(
            "SELECT a.* FROM applications a JOIN direct_jobs j ON j.id=a.job_id WHERE a.id=? AND j.employer_id=?",
            (app_id, u["id"]),
        ).fetchone()
        if not a:
            return A.err(h, 404, "not_found", "Application not found.")
        t = A.now_ts()
        conn.execute(
            "UPDATE applications SET status=?, status_updated_ts=?, first_response_ts=COALESCE(first_response_ts, ?) WHERE id=?",
            (status, t, t, app_id),
        )
        a = conn.execute("SELECT * FROM applications WHERE id=?", (app_id,)).fetchone()
        A.respond(h, 200, {"ok": True, "application": app_view(a, t), "message": "Status updated. The applicant can see it in their tracker."})
    finally:
        conn.close()


# ---------- public ----------
def public_jobs(h: Any) -> None:
    conn = A.connect()
    try:
        A.respond(h, 200, {"ok": True, "jobs": live_jobs(conn)})
    finally:
        conn.close()


def get_live_job(conn: sqlite3.Connection, ident: str) -> tuple[sqlite3.Row | None, sqlite3.Row | None]:
    jid = parse_job_id(ident)
    if not jid:
        return None, None
    j = conn.execute("SELECT * FROM direct_jobs WHERE id=? AND status='live' AND (closes_at IS NULL OR closes_at>?)", (jid, A.now_ts())).fetchone()
    if not j:
        return None, None
    e = employer_row(conn, j["employer_id"])
    return (j, e) if e else (None, None)


def public_job(h: Any, ident: str) -> None:
    conn = A.connect()
    try:
        j, e = get_live_job(conn, ident)
        if not j:
            return A.err(h, 404, "not_found", "That job is not available.")
        A.respond(h, 200, {"ok": True, "job": job_public(conn, j, e)})
    finally:
        conn.close()


def public_founding(h: Any) -> None:
    conn = A.connect()
    try:
        A.respond(h, 200, {"ok": True, **founding_counts(conn), "free_days": FOUNDING_DAYS})
    finally:
        conn.close()


def public_employer(h: Any) -> None:
    slug = clean(qs_get(h, "e"), 80)
    conn = A.connect()
    try:
        e = conn.execute("SELECT * FROM employers WHERE slug=?", (slug,)).fetchone() if slug else None
        if not e:
            return A.err(h, 404, "not_found", "Employer not found.")
        has_live = conn.execute("SELECT 1 FROM direct_jobs WHERE employer_id=? AND status='live'", (e["user_id"],)).fetchone()
        if not has_live and not e["trusted"]:
            return A.err(h, 404, "not_found", "Employer not found.")
        jobs = [j for j in live_jobs(conn) if j["employer"]["slug"] == slug]
        A.respond(h, 200, {"ok": True, "employer": employer_public(conn, e), "jobs": jobs})
    finally:
        conn.close()


# ---------- seekers ----------
def seeker_apply(h: Any, ident: str, rate_hit: Any) -> None:
    conn = A.connect()
    try:
        u = need_role(h, conn, "seeker")
        if not u:
            return
        ok, _ = rate_hit("apply:%d" % u["id"], 30, 86400)
        if not ok:
            return A.too_many(h, "You've reached today's application limit. Try again tomorrow.")
        j, e = get_live_job(conn, ident)
        if not j:
            return A.err(h, 404, "not_found", "That job is no longer open.")
        if j["apply_mode"] != "yuphired":
            return A.err(h, 400, "external", "This employer takes applications on their own site.")
        body = h.read_json()
        if body.get("fax"):
            return A.respond(h, 201, {"ok": True, "message": "Application sent."})
        resume = clean(body.get("resume_text"), MAX_RESUME, True)
        note = clean(body.get("note"), MAX_NOTE, True)
        name = clean(body.get("resume_name"), 120)
        if len(resume) < 80:
            return A.err(h, 400, "resume", "Add your resume (upload a file or paste at least a few lines).")
        if body.get("share_consent") is not True:
            return A.err(h, 400, "consent", "Please confirm that YupHired may share your resume and note with this employer.")
        try:
            cur = conn.execute(
                "INSERT INTO applications(job_id,seeker_id,resume_text,resume_name,note,applied_ts) VALUES(?,?,?,?,?,?)",
                (j["id"], u["id"], resume, name, note, A.now_ts()),
            )
        except sqlite3.IntegrityError:
            return A.err(h, 409, "exists", "You already applied to this job. Check your tracker for the employer's status.")
        A.log("application created")
        A.respond(h, 201, {"ok": True, "id": cur.lastrowid,
                           "message": "Application sent to %s. They are expected to give you a status update within 14 days. Track it in your tracker." % e["company"]})
    finally:
        conn.close()


def seeker_rows(conn: sqlite3.Connection, uid: int, job_id: int | None = None) -> list[dict[str, Any]]:
    now = A.now_ts()
    sql = ("SELECT a.*, j.title, j.id AS jid, j.status AS job_status, e.company, e.slug FROM applications a "
           "JOIN direct_jobs j ON j.id=a.job_id JOIN employers e ON e.user_id=j.employer_id WHERE a.seeker_id=?")
    args: list[Any] = [uid]
    if job_id:
        sql += " AND j.id=?"
        args.append(job_id)
    out = []
    for a in conn.execute(sql + " ORDER BY a.applied_ts DESC", args):
        v = app_view(a, now)
        v.update({"job_id": "yh-%d" % a["jid"], "title": a["title"], "company": a["company"],
                  "job_url": "/jobs/yh-%d-%s" % (a["jid"], slugify(a["title"])), "job_open": a["job_status"] == "live",
                  "employer_url": "/company.html?e=" + quote(a["slug"])})
        out.append(v)
    return out


def seeker_list(h: Any) -> None:
    conn = A.connect()
    try:
        u = A.need_user(h, conn)
        if not u:
            return
        if (u["role"] or "seeker") != "seeker":
            return A.respond(h, 200, {"ok": True, "applications": []})
        A.respond(h, 200, {"ok": True, "applications": seeker_rows(conn, u["id"])})
    finally:
        conn.close()


def seeker_one(h: Any, ident: str) -> None:
    conn = A.connect()
    try:
        u = A.user_from_request(conn, h)
        jid = parse_job_id(ident)
        if not u or not jid or (u["role"] or "seeker") != "seeker":
            return A.respond(h, 200, {"ok": True, "application": None, "role": (u["role"] if u else None)})
        rows = seeker_rows(conn, u["id"], jid)
        A.respond(h, 200, {"ok": True, "application": rows[0] if rows else None, "role": "seeker"})
    finally:
        conn.close()


# ---------- admin ----------
def admin(h: Any, method: str, route: str) -> None:
    conn = A.connect()
    try:
        m = None
        if route == "/api/admin/jobs" and method in ("GET", "HEAD"):
            status = qs_get(h, "status") or "pending"
            rows = conn.execute("SELECT * FROM direct_jobs WHERE status=? ORDER BY id DESC LIMIT 200", (status,)).fetchall() \
                if status != "all" else conn.execute("SELECT * FROM direct_jobs ORDER BY id DESC LIMIT 200").fetchall()
            out = []
            for j in rows:
                e = employer_row(conn, j["employer_id"])
                if not e:
                    continue
                u = conn.execute("SELECT email FROM users WHERE id=?", (e["user_id"],)).fetchone()
                d = job_public(conn, j, e)
                d.update({"num_id": j["id"], "status": j["status"], "created_at": iso(j["created_at"]),
                          "employer_admin": {"id": e["user_id"], "email": u["email"] if u else "", "company": e["company"],
                                             "website": e["website"], "location": e["location"], "contact_name": e["contact_name"],
                                             "trusted": bool(e["trusted"]), "is_us": bool(e["is_dfw"]),
                                             "founding_requested": bool(e["founding_requested"]), "founding": bool(e["founding"])}})
                out.append(d)
            return A.respond(h, 200, {"ok": True, "jobs": out, "founding_program": founding_counts(conn)})
        if (m := re.match(r"^/api/admin/jobs/(\d+)/(approve|reject)$", route)) and method == "POST":
            jid, action = int(m.group(1)), m.group(2)
            j = conn.execute("SELECT * FROM direct_jobs WHERE id=?", (jid,)).fetchone()
            if not j:
                return A.err(h, 404, "not_found", "Job not found.")
            body = h.read_json()
            t = A.now_ts()
            if action == "reject":
                reason = clean(body.get("reason"), 300) or "Did not meet posting guidelines."
                conn.execute("UPDATE direct_jobs SET status='rejected', reject_reason=? WHERE id=?", (reason, jid))
                return A.respond(h, 200, {"ok": True, "status": "rejected"})
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE direct_jobs SET status='live', reject_reason=NULL, approved_at=COALESCE(approved_at, ?), closes_at=? WHERE id=?",
                         (t, t + JOB_DAYS * DAY, jid))
            e = employer_row(conn, j["employer_id"])
            if body.get("trust") is True:
                conn.execute("UPDATE employers SET trusted=1 WHERE user_id=?", (e["user_id"],))
            granted = False
            if e["founding_requested"] and not e["founding"] and e["is_dfw"] and founding_counts(conn)["left"] > 0:
                conn.execute("UPDATE employers SET founding=1, founding_at=?, founding_until=? WHERE user_id=?",
                             (t, t + FOUNDING_DAYS * DAY, e["user_id"]))
                granted = True
            conn.execute("COMMIT")
            seo_kick()
            return A.respond(h, 200, {"ok": True, "status": "live", "founding_granted": granted, "founding_program": founding_counts(conn)})
        if route == "/api/admin/employers" and method in ("GET", "HEAD"):
            out = []
            for e in conn.execute("SELECT e.*, u.email FROM employers e JOIN users u ON u.id=e.user_id ORDER BY e.created_at DESC LIMIT 500"):
                st = response_stats(conn, e["user_id"])
                out.append({"id": e["user_id"], "email": e["email"], "company": e["company"], "slug": e["slug"],
                            "website": e["website"], "location": e["location"], "contact_name": e["contact_name"],
                            "is_us": bool(e["is_dfw"]), "trusted": bool(e["trusted"]),
                            "founding_requested": bool(e["founding_requested"]), "founding": bool(e["founding"]),
                            "founding_until": iso(e["founding_until"]), "badge": st["badge"], "stats": st,
                            "guarantee_signed": bool(e["guarantee_signed"]), "created_at": iso(e["created_at"])})
            return A.respond(h, 200, {"ok": True, "employers": out, "founding_program": founding_counts(conn)})
        if (m := re.match(r"^/api/admin/employers/(\d+)/(trust|founding|guarantee)$", route)) and method == "POST":
            eid, field = int(m.group(1)), m.group(2)
            on = h.read_json().get("on") is True
            e = employer_row(conn, eid)
            if not e:
                return A.err(h, 404, "not_found", "Employer not found.")
            if field == "trust":
                conn.execute("UPDATE employers SET trusted=? WHERE user_id=?", (1 if on else 0, eid))
            elif field == "guarantee":
                conn.execute("UPDATE employers SET guarantee_signed=? WHERE user_id=?", (1 if on else 0, eid))
            else:
                if on and not e["founding"] and founding_counts(conn)["left"] <= 0:
                    return A.err(h, 409, "full", "All 25 Founding Employer spots are taken.")
                t = A.now_ts()
                if on and not e["founding"]:
                    conn.execute("UPDATE employers SET founding=1, founding_at=?, founding_until=? WHERE user_id=?", (t, t + FOUNDING_DAYS * DAY, eid))
                elif not on:
                    conn.execute("UPDATE employers SET founding=0, founding_at=NULL, founding_until=NULL WHERE user_id=?", (eid,))
            return A.respond(h, 200, {"ok": True, "founding_program": founding_counts(conn)})
        if route == "/api/admin/employer-optins" and method in ("GET", "HEAD"):
            rows = conn.execute("SELECT * FROM employer_optins ORDER BY id DESC LIMIT 2000").fetchall()
            return A.respond(h, 200, {"ok": True, "total": len(rows),
                                      "active": sum(1 for r in rows if not r["unsubscribed_at"]),
                                      "optins": [{"id": r["id"], "email": r["email"], "name": r["name"], "company": r["company"],
                                                  "source": r["source"], "consent_text": r["consent_text"], "consent_version": r["consent_version"],
                                                  "ip": r["ip"], "created_at": iso(r["created_at"]), "last_submitted_at": iso(r["last_submitted_at"]),
                                                  "submit_count": r["submit_count"], "unsubscribed_at": iso(r["unsubscribed_at"])} for r in rows]})
        if route == "/api/admin/employer-optins.csv" and method in ("GET", "HEAD"):
            rows = conn.execute("SELECT * FROM employer_optins WHERE unsubscribed_at IS NULL ORDER BY created_at, id").fetchall()
            return A.respond(h, 200, {}, content_type="text/csv; charset=utf-8", raw=optin_csv(rows).encode("utf-8"),
                             extra={"Content-Disposition": 'attachment; filename="yuphired-employer-optins.csv"'})
        if (m := re.match(r"^/api/admin/employer-optins/(\d+)/(unsubscribe|delete)$", route)) and method == "POST":
            oid, act = int(m.group(1)), m.group(2)
            if act == "delete":
                n = conn.execute("DELETE FROM employer_optins WHERE id=?", (oid,)).rowcount
            else:
                n = conn.execute("UPDATE employer_optins SET unsubscribed_at=? WHERE id=? AND unsubscribed_at IS NULL", (A.now_ts(), oid)).rowcount
            return A.respond(h, 200, {"ok": True, "changed": n})
        if route == "/api/admin/guarantees" and method in ("GET", "HEAD"):
            rows = conn.execute("SELECT * FROM guarantees ORDER BY id DESC LIMIT 500").fetchall()
            return A.respond(h, 200, {"ok": True, "guarantees": [
                {"id": r["id"], "company": r["company"], "contact_name": r["contact_name"], "title": r["title"],
                 "email": r["email"], "website": r["website"], "commitments": json.loads(r["commitments"]),
                 "signature": r["signature"], "sign_date": r["sign_date"], "version": r["version"],
                 "employer_id": r["employer_id"], "is_test": bool(r["is_test"]), "created_at": iso(r["created_at"])}
                for r in rows]})
        if (m := re.match(r"^/api/admin/guarantees/(\d+)/(link|delete)$", route)) and method == "POST":
            gid, act = int(m.group(1)), m.group(2)
            if act == "delete":
                n = conn.execute("DELETE FROM guarantees WHERE id=?", (gid,)).rowcount
                return A.respond(h, 200, {"ok": True, "deleted": n})
            try:
                eid = int(h.read_json().get("employer_id"))
            except (TypeError, ValueError):
                return A.err(h, 400, "bad_request", "employer_id is required.")
            if not employer_row(conn, eid):
                return A.err(h, 404, "not_found", "Employer not found.")
            conn.execute("UPDATE guarantees SET employer_id=? WHERE id=?", (eid, gid))
            conn.execute("UPDATE employers SET guarantee_signed=1 WHERE user_id=?", (eid,))
            return A.respond(h, 200, {"ok": True})
        if route == "/api/admin/test/backdate" and method == "POST":
            # QA only: shift one application's timestamps back to simulate the passage of time.
            body = h.read_json()
            try:
                aid = int(body.get("application_id"))
                days = float(body.get("days"))
            except (TypeError, ValueError):
                return A.err(h, 400, "bad_request", "application_id and days are required.")
            if not (0 < days <= 365):
                return A.err(h, 400, "bad_request", "days must be between 0 and 365.")
            shift = int(days * DAY)
            n = conn.execute(
                "UPDATE applications SET applied_ts=applied_ts-?, first_response_ts=CASE WHEN first_response_ts IS NULL THEN NULL ELSE first_response_ts-? END WHERE id=?",
                (shift, shift if body.get("shift_response") is True else 0, aid),
            ).rowcount
            return A.respond(h, 200, {"ok": True, "updated": n})
        A.err(h, 404, "not_found", "Not found.")
    finally:
        conn.close()


# ---------- server-rendered direct job page + sitemap ----------
_tpl_cache: dict[str, tuple[float, str]] = {}


def read_static(name: str) -> str | None:
    path = os.path.join(site_root(), name)
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return None
    c = _tpl_cache.get(path)
    if c and c[0] == mt:
        return c[1]
    with open(path, "r", encoding="utf-8") as f:
        txt = f.read()
    _tpl_cache[path] = (mt, txt)
    return txt


def send_html(h: Any, status: int, body: str) -> None:
    raw = body.encode("utf-8")
    h.send_response(status)
    h.send_header("Content-Type", "text/html; charset=utf-8")
    h.send_header("Content-Length", str(len(raw)))
    h.send_header("Cache-Control", "no-cache, must-revalidate")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.end_headers()
    if h.command != "HEAD":
        h.wfile.write(raw)


def json_ld(job: dict[str, Any], j: sqlite3.Row, e: sqlite3.Row) -> dict[str, Any]:
    """Google for Jobs JobPosting markup. Only ever used on the page of ONE job posted directly on YupHired."""
    org: dict[str, Any] = {"@type": "Organization", "name": e["company"]}
    if e["website"]:
        org["sameAs"] = e["website"]
    d: dict[str, Any] = {
        "@context": "https://schema.org/", "@type": "JobPosting",
        "title": j["title"], "description": job["description_html"],
        "identifier": {"@type": "PropertyValue", "name": "YupHired", "value": job["id"]},
        "datePosted": (job["posted_at"] or "")[:10],
        "employmentType": j["employment_type"],
        "hiringOrganization": org,
        "directApply": j["apply_mode"] == "yuphired",
        "url": SITE + job_path(j),
    }
    if job.get("expires_at"):  # only when the employer set a close date (Google: omit if unknown)
        d["validThrough"] = job["expires_at"]
    if j["pay_min"] and j["pay_max"]:
        d["baseSalary"] = {"@type": "MonetaryAmount", "currency": "USD",
                           "value": {"@type": "QuantitativeValue", "minValue": j["pay_min"], "maxValue": j["pay_max"],
                                     "unitText": "HOUR" if j["pay_period"] == "hour" else "YEAR"}}
    if j["work_type"] == "remote":
        d["jobLocationType"] = "TELECOMMUTE"
        d["applicantLocationRequirements"] = {"@type": "Country", "name": "USA"}
    if j["city"] and j["state"]:
        d["jobLocation"] = {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": j["city"],
                                                           "addressRegion": j["state"], "addressCountry": "US"}}
    return d


_seo_lock = threading.Lock()
_seo_pending = False


def seo_kick() -> None:
    """Rebuild the landing pages / sitemap data a few seconds after a direct job goes live or closes
    (only in production, where docker-entrypoint.sh sets SEO_AUTOREGEN=1)."""
    global _seo_pending
    if os.environ.get("SEO_AUTOREGEN") != "1":
        return
    with _seo_lock:
        if _seo_pending:
            return
        _seo_pending = True

    def work() -> None:
        global _seo_pending
        time.sleep(5)
        with _seo_lock:
            _seo_pending = False
        try:
            import seo_pages
            seo_pages.run(ping=True)
        except Exception as ex:  # noqa: BLE001
            print("[seo] regen failed: %r" % (ex,), flush=True)

    threading.Thread(target=work, daemon=True).start()


def _fit(options: list[str], limit: int) -> str:
    for o in options:
        if len(o) <= limit:
            return o
    return options[-1][:limit - 1].rstrip() + "…"


def job_page(h: Any, ident: str) -> None:
    tpl = read_static("job.html")
    if tpl is None:
        return send_html(h, 500, "<h1>Unavailable</h1>")
    conn = A.connect()
    try:
        j, e = get_live_job(conn, ident.rstrip("/"))
        head_extra = '<base href="/">'
        if not j:
            body = re.sub(r'<meta name="robots" content="[^"]*">', '<meta name="robots" content="noindex">', tpl, count=1)
            body = body.replace("<head>", "<head>" + head_extra, 1)
            return send_html(h, 404, body.replace('id="jobRoot"', 'id="jobRoot" data-direct-id="missing"', 1))
        job = job_public(conn, j, e)
        canon = SITE + job_path(j)
        title = _fit(["%s at %s | %s | YupHired" % (j["title"], e["company"], job["salary_text"]),
                      "%s at %s | YupHired" % (j["title"], e["company"]), "%s | YupHired" % j["title"]], 60)
        closes = ""
        if j["closes_at"]:
            closes = datetime.fromtimestamp(j["closes_at"], timezone.utc).strftime("%b ") + str(datetime.fromtimestamp(j["closes_at"], timezone.utc).day)
        cta = ("Closes %s — click now to apply." % closes) if closes else "Click now to apply while it's open."
        desc = _fit(["%s at %s, %s. Pay %s. 14-day reply standard. %s" % (j["title"], e["company"], job["location"], job["salary_text"], cta),
                     "%s at %s, %s. Pay %s. %s" % (j["title"], e["company"], job["location"], job["salary_text"], cta),
                     "%s at %s. Pay %s. %s" % (j["title"], e["company"], job["salary_text"], cta),
                     "%s at %s. %s" % (j["title"], e["company"], cta)], 155)
        ld = json.dumps(json_ld(job, j, e), ensure_ascii=False).replace("</", "<\\/")
        boot = json.dumps(job, ensure_ascii=False).replace("</", "<\\/")
        esc = html.escape
        head_extra += (
            '<link rel="canonical" href="%s">' % esc(canon) +
            '<meta property="og:type" content="website"><meta property="og:site_name" content="YupHired">'
            '<meta property="og:title" content="%s"><meta property="og:description" content="%s">' % (esc(title), esc(desc)) +
            '<meta property="og:url" content="%s"><meta property="og:image" content="%s/og-image.png?v=20261130-1608">' % (esc(canon), SITE) +
            '<meta name="twitter:card" content="summary_large_image">'
            '<meta name="twitter:title" content="%s"><meta name="twitter:description" content="%s">' % (esc(title), esc(desc)) +
            '<meta name="twitter:image" content="%s/og-image.png?v=20261130-1608">' % SITE +
            '<script type="application/ld+json">%s</script>' % ld +
            '<script id="directJobData" type="application/json">%s</script>' % boot
        )
        body = tpl
        body = re.sub(r"<title>.*?</title>", "<title>%s</title>" % esc(title), body, count=1, flags=re.S)
        body = re.sub(r'<meta name="description" content="[^"]*">', '<meta name="description" content="%s">' % esc(desc), body, count=1)
        body = re.sub(r'<meta name="robots" content="[^"]*">', '<meta name="robots" content="index,follow">', body, count=1)
        body = re.sub(r'<link rel="canonical"[^>]*>', '', body)
        body = re.sub(r'<meta property="og:[^>]*>|<meta name="twitter:[^>]*>', '', body)
        body = body.replace("<head>", "<head>" + head_extra, 1)
        body = body.replace('id="jobRoot"', 'id="jobRoot" data-direct-id="%s"' % esc(job["id"]), 1)
        send_html(h, 200, body)
    finally:
        conn.close()


# Only pages that are indexable (index,follow) belong in the sitemap. Aggregated third-party
# listings (job.html?id=...) are noindex and deliberately NOT listed; the state / job-type landing
# pages (generated by seo_pages.py) and direct employer job pages are.
def sitemap_entries() -> list[tuple[str, str | None]]:
    out: list[tuple[str, str | None]] = []
    try:
        import seo_pages  # lazy: seo_pages imports this module
        out.extend(seo_pages.indexable_entries())  # static indexable pages + landing/hub pages, lastmod = last content change
    except Exception:
        pass
    if not out:  # generator has not produced its state yet: still list the core pages
        out = [(SITE + "/" + p, None) for p in ("", "about.html", "employer.html", "no-ghosting.html", "founding-employers.html", "guarantee.html", "employer-benefits.html", "creator.html")]
    conn = A.connect()
    try:
        slugs = set()
        for j in live_jobs(conn):
            out.append((SITE + j["url"], (j["posted_at"] or "")[:10] or None))
            slugs.add(j["employer"]["slug"])
        for sl in sorted(slugs):
            out.append((SITE + "/company.html?e=" + quote(sl), None))
    finally:
        conn.close()
    return out


def sitemap(h: Any) -> None:
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    seen = set()
    for loc, lastmod in sitemap_entries():
        if loc in seen:
            continue
        seen.add(loc)
        out.append("<url><loc>%s</loc>%s</url>" % (html.escape(loc), ("<lastmod>%s</lastmod>" % lastmod) if lastmod else ""))
    out.append("</urlset>")
    raw = "\n".join(out).encode("utf-8")
    h.send_response(200)
    h.send_header("Content-Type", "application/xml; charset=utf-8")
    h.send_header("Content-Length", str(len(raw)))
    h.send_header("Cache-Control", "public, max-age=1800")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.end_headers()
    if h.command != "HEAD":
        h.wfile.write(raw)
