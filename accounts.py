"""YupHired job-seeker accounts, marketing consent list, and admin export.

Stdlib only (sqlite3, hashlib.scrypt). Imported by api_server.py.
Data lives in SQLite at $DATA_DIR/yuphired.db (a Fly volume mounted at /data).

Rules:
- Passwords are never stored or logged in plain text (scrypt, per-user salt).
- Session tokens are random; only their SHA-256 is stored.
- Marketing consent is opt-in only (default 0) and every change is logged.
- Never log emails, passwords, tokens or tracker/resume content.
"""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

SESSION_COOKIE = "yh_session"
SESSION_TTL = 30 * 86400
RESET_TTL = 3600
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1
SCRYPT_MAXMEM = 96 * 1024 * 1024
MIN_PASSWORD = 10
MAX_PASSWORD = 200
MAX_TRACKER_BYTES = 100_000
CONSENT_TEXT_VERSION = "2026-11-28-v1"
CONSENT_TEXT = "Email me job tips and YupHired updates"
_hash_sem = threading.BoundedSemaphore(2)
_db_lock = threading.Lock()
_inited: set[str] = set()

COMMON_PASSWORDS = {
    "password12", "password123", "1234567890", "qwertyuiop", "iloveyou12",
    "letmein1234", "welcome123", "yuphired123", "password1234", "1q2w3e4r5t",
}

EMAIL_RE = re.compile(r"[A-Z0-9][A-Z0-9._%+\-]*@[A-Z0-9](?:[A-Z0-9\-]*[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9\-]*[A-Z0-9])?)*\.[A-Z]{2,}", re.I)


# ---------- helpers ----------
def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_ts() -> int:
    return int(time.time())


def data_dir() -> str:
    return (os.environ.get("DATA_DIR") or "/data").rstrip("/") or "/data"


def db_path() -> str:
    return os.path.join(data_dir(), "yuphired.db")


def connect() -> sqlite3.Connection:
    path = db_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    if path not in _inited:
        with _db_lock:
            if path not in _inited:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=FULL")
                init_schema(conn)
                try:
                    os.chmod(path, 0o600)
                except OSError:
                    pass
                _inited.add(path)
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          email TEXT NOT NULL UNIQUE,
          pw_hash TEXT NOT NULL,
          created_at TEXT NOT NULL,
          last_login_at TEXT,
          marketing_opt_in INTEGER NOT NULL DEFAULT 0,
          opted_in_at TEXT,
          opted_out_at TEXT,
          consent_source TEXT,
          unsub_token TEXT NOT NULL UNIQUE,
          tracker_json TEXT,
          tracker_updated_at TEXT,
          creator_token TEXT
        );
        CREATE TABLE IF NOT EXISTS sessions (
          token_hash TEXT PRIMARY KEY,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          created_at INTEGER NOT NULL,
          expires_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
        CREATE TABLE IF NOT EXISTS reset_tokens (
          token_hash TEXT PRIMARY KEY,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          expires_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS consent_log (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          action TEXT NOT NULL,
          source TEXT NOT NULL,
          text_version TEXT,
          at TEXT NOT NULL
        );
        """
    )
    import employers  # employer tables + users.role migration
    employers.init_schema(conn)


def log(msg: str) -> None:
    print(msg, flush=True)


def normalize_email(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    e = raw.strip().lower()
    if len(e) > 254 or not EMAIL_RE.fullmatch(e) or ".." in e:
        return ""
    return e


# ---------- passwords ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    with _hash_sem:
        dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, maxmem=SCRYPT_MAXMEM, dklen=32)
    return "scrypt$%d$%d$%d$%s$%s" % (SCRYPT_N, SCRYPT_R, SCRYPT_P, salt.hex(), dk.hex())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_hex, dk_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        with _hash_sem:
            dk = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=int(n), r=int(r), p=int(p), maxmem=SCRYPT_MAXMEM, dklen=len(dk_hex) // 2)
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


_DUMMY_HASH = None


def dummy_verify(password: str) -> None:
    """Spend the same time as a real verify so unknown emails are not detectable by timing."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("dummy-password-for-timing")
    verify_password(password, _DUMMY_HASH)


def password_problem(password: Any, email: str = "") -> str:
    if not isinstance(password, str):
        return "Enter a password."
    if len(password) < MIN_PASSWORD:
        return "Use a password with at least %d characters." % MIN_PASSWORD
    if len(password) > MAX_PASSWORD:
        return "That password is too long (max %d characters)." % MAX_PASSWORD
    if password.lower() in COMMON_PASSWORDS or (email and password.lower() == email):
        return "That password is too easy to guess. Please choose another."
    return ""


# ---------- sessions ----------
def tok_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    t = now_ts()
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (t,))
    conn.execute("INSERT INTO sessions(token_hash,user_id,created_at,expires_at) VALUES(?,?,?,?)", (tok_hash(token), user_id, t, t + SESSION_TTL))
    return token


def parse_cookies(header: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in (header or "").split(";"):
        k, sep, v = part.strip().partition("=")
        if sep and k:
            out[k] = v
    return out


def cookie_header(token: str, max_age: int) -> str:
    parts = [f"{SESSION_COOKIE}={token}", "Path=/", f"Max-Age={max_age}", "HttpOnly", "SameSite=Lax"]
    if os.environ.get("COOKIE_INSECURE") != "1":
        parts.append("Secure")
    return "; ".join(parts)


def user_from_request(conn: sqlite3.Connection, h: Any) -> sqlite3.Row | None:
    tok = parse_cookies(h.headers.get("Cookie") or "").get(SESSION_COOKIE, "")
    if not tok or len(tok) > 100:
        return None
    return conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?",
        (tok_hash(tok), now_ts()),
    ).fetchone()


# ---------- request plumbing ----------
def client_ip(h: Any) -> str:
    return (h.headers.get("Fly-Client-IP") or h.headers.get("X-Real-IP") or (h.client_address[0] if h.client_address else "") or "0.0.0.0").strip()


def respond(h: Any, status: int, payload: dict[str, Any], cookie: str | None = None, content_type: str = "application/json; charset=utf-8", raw: bytes | None = None, extra: dict[str, str] | None = None) -> None:
    body = raw if raw is not None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    h.send_response(status)
    h.send_header("Content-Type", content_type)
    h.send_header("Content-Length", str(len(body)))
    h.send_header("Cache-Control", "no-store")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.send_header("Referrer-Policy", "no-referrer")
    if cookie:
        h.send_header("Set-Cookie", cookie)
    for k, v in (extra or {}).items():
        h.send_header(k, v)
    h.end_headers()
    if h.command != "HEAD":
        h.wfile.write(body)


def err(h: Any, status: int, code: str, message: str, **kw: Any) -> None:
    respond(h, status, {"ok": False, "error": code, "message": message}, **kw)


def same_origin_ok(h: Any) -> bool:
    """CSRF guard for state-changing calls: JSON content-type plus matching Origin."""
    ctype = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if ctype != "application/json":
        return False
    origin = h.headers.get("Origin")
    if origin and origin != "null":
        host = (h.headers.get("Host") or "").lower()
        try:
            if urlparse(origin).netloc.lower() != host:
                return False
        except Exception:
            return False
    elif origin == "null":
        return False
    return True


def public_user(u: sqlite3.Row) -> dict[str, Any]:
    return {
        "email": u["email"],
        "marketing_opt_in": bool(u["marketing_opt_in"]),
        "created_at": u["created_at"],
        "has_creator_access": bool(u["creator_token"]),
        "role": (u["role"] if "role" in u.keys() else None) or "seeker",
    }


def log_consent(conn: sqlite3.Connection, user_id: int, action: str, source: str) -> None:
    conn.execute("INSERT INTO consent_log(user_id,action,source,text_version,at) VALUES(?,?,?,?,?)", (user_id, action, source, CONSENT_TEXT_VERSION, now_iso()))


def set_marketing(conn: sqlite3.Connection, user_id: int, opt_in: bool, source: str) -> None:
    t = now_iso()
    if opt_in:
        conn.execute("UPDATE users SET marketing_opt_in=1, opted_in_at=?, opted_out_at=NULL, consent_source=? WHERE id=?", (t, source, user_id))
        log_consent(conn, user_id, "opt_in", source)
    else:
        conn.execute("UPDATE users SET marketing_opt_in=0, opted_out_at=? WHERE id=?", (t, user_id))
        log_consent(conn, user_id, "opt_out", source)


# ---------- main router ----------
def handle(h: Any, method: str, route: str, rate_hit: Any, rate_undo: Any, verify_token: Any) -> bool:
    """Return True if the route was handled here."""
    if not (route.startswith("/api/auth/") or route.startswith("/api/account") or route == "/api/unsubscribe" or route.startswith("/api/admin/")):
        return False
    ip = client_ip(h)
    if route.startswith("/api/admin/"):
        return admin(h, method, route, ip, rate_hit)

    mutating = method == "POST" or method == "PUT" or method == "DELETE"
    if mutating and not same_origin_ok(h):
        err(h, 403, "csrf", "That request was blocked. Reload the page and try again.")
        return True

    if route == "/api/auth/signup" and method == "POST":
        signup(h, ip, rate_hit)
    elif route == "/api/auth/login" and method == "POST":
        login(h, ip, rate_hit, rate_undo)
    elif route == "/api/auth/logout" and method == "POST":
        logout(h)
    elif route == "/api/auth/me" and method in ("GET", "HEAD"):
        me(h)
    elif route == "/api/auth/forgot" and method == "POST":
        forgot(h, ip, rate_hit)
    elif route == "/api/auth/reset" and method == "POST":
        reset(h, ip, rate_hit)
    elif route == "/api/unsubscribe" and method == "POST":
        unsubscribe(h, ip, rate_hit)
    elif route == "/api/account" and method in ("GET", "HEAD"):
        account_get(h)
    elif route == "/api/account/marketing" and method == "POST":
        account_marketing(h)
    elif route == "/api/account/password" and method == "POST":
        account_password(h, ip, rate_hit)
    elif route == "/api/account/delete" and method == "POST":
        account_delete(h, ip, rate_hit)
    elif route == "/api/account/tracker" and method in ("GET", "HEAD", "PUT"):
        account_tracker(h, method)
    elif route == "/api/account/creator" and method == "POST":
        account_creator(h, verify_token)
    else:
        err(h, 404, "not_found", "Not found.")
    return True


def need_user(h: Any, conn: sqlite3.Connection) -> sqlite3.Row | None:
    u = user_from_request(conn, h)
    if not u:
        err(h, 401, "auth", "Please sign in.")
    return u


def too_many(h: Any, msg: str = "Too many attempts. Please wait a few minutes and try again.") -> None:
    err(h, 429, "rate", msg, extra={"Retry-After": "600"})


def signup(h: Any, ip: str, rate_hit: Any) -> None:
    ok, _ = rate_hit("su:" + ip, int(os.environ.get("SIGNUP_IP_LIMIT") or 8), 3600)
    ok2, _ = rate_hit("su:all", 300, 3600)
    if not ok or not ok2:
        return too_many(h)
    body = h.read_json()
    if body.get("website"):  # honeypot: real people never fill this hidden field
        return respond(h, 200, {"ok": True, "user": {"email": "", "marketing_opt_in": False}})
    email = normalize_email(body.get("email"))
    password = body.get("password")
    if not email:
        return err(h, 400, "email", "Enter a valid email address.")
    problem = password_problem(password, email)
    if problem:
        return err(h, 400, "password", problem)
    if body.get("accept_terms") is not True:
        return err(h, 400, "terms", "Please agree to the Terms and Privacy Policy to create an account.")
    opt_in = body.get("marketing_opt_in") is True  # strictly opt-in; anything else is "no"
    pw_hash = hash_password(password)
    conn = connect()
    try:
        t = now_iso()
        try:
            cur = conn.execute(
                "INSERT INTO users(email,pw_hash,created_at,last_login_at,unsub_token) VALUES(?,?,?,?,?)",
                (email, pw_hash, t, t, secrets.token_urlsafe(24)),
            )
        except sqlite3.IntegrityError:
            return err(h, 409, "exists", "An account with that email already exists. Try signing in instead.")
        uid = cur.lastrowid
        if opt_in:
            set_marketing(conn, uid, True, "signup_form")
        token = create_session(conn, uid)
        u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        log("signup ok opt_in=%s" % opt_in)
        respond(h, 201, {"ok": True, "user": public_user(u)}, cookie=cookie_header(token, SESSION_TTL))
    finally:
        conn.close()


def login(h: Any, ip: str, rate_hit: Any, rate_undo: Any) -> None:
    ok, _ = rate_hit("li:" + ip, 20, 600)
    if not ok:
        return too_many(h)
    body = h.read_json()
    email = normalize_email(body.get("email"))
    password = body.get("password")
    if not email or not isinstance(password, str) or not password or len(password) > MAX_PASSWORD:
        return err(h, 401, "credentials", "Email or password is incorrect.")
    # Per-account failed-attempt limiter (slows guessing from many IPs).
    ok_e, _ = rate_hit("lf:" + email, 8, 900)
    if not ok_e:
        return too_many(h)
    conn = connect()
    try:
        u = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if not u:
            dummy_verify(password)
            return err(h, 401, "credentials", "Email or password is incorrect.")
        if not verify_password(password, u["pw_hash"]):
            return err(h, 401, "credentials", "Email or password is incorrect.")
        conn.execute("UPDATE users SET last_login_at=? WHERE id=?", (now_iso(), u["id"]))
        token = create_session(conn, u["id"])
        # success: refund this email's failure budget
        rate_undo("lf:" + email)
        respond(h, 200, {"ok": True, "user": public_user(u)}, cookie=cookie_header(token, SESSION_TTL))
    finally:
        conn.close()


def logout(h: Any) -> None:
    conn = connect()
    try:
        tok = parse_cookies(h.headers.get("Cookie") or "").get(SESSION_COOKIE, "")
        if tok:
            conn.execute("DELETE FROM sessions WHERE token_hash=?", (tok_hash(tok),))
        respond(h, 200, {"ok": True}, cookie=cookie_header("", 0))
    finally:
        conn.close()


def me(h: Any) -> None:
    conn = connect()
    try:
        u = user_from_request(conn, h)
        respond(h, 200, {"ok": True, "user": public_user(u) if u else None})
    finally:
        conn.close()


def forgot(h: Any, ip: str, rate_hit: Any) -> None:
    ok, _ = rate_hit("fg:" + ip, 5, 3600)
    if not ok:
        return too_many(h)
    h.read_json()
    # Stub: no email service is connected yet, so we cannot mail a reset link.
    respond(h, 200, {
        "ok": True,
        "email_available": False,
        "message": "Password-reset emails are not switched on yet. Email michael.perry@theboaco.com from the address on your account and we will send you a one-time reset link.",
    })


def reset(h: Any, ip: str, rate_hit: Any) -> None:
    ok, _ = rate_hit("rs:" + ip, 10, 3600)
    if not ok:
        return too_many(h)
    body = h.read_json()
    token = body.get("token")
    password = body.get("password")
    if not isinstance(token, str) or not token or len(token) > 100:
        return err(h, 400, "token", "This reset link is not valid or has expired.")
    problem = password_problem(password)
    if problem:
        return err(h, 400, "password", problem)
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM reset_tokens WHERE token_hash=? AND expires_at>?", (tok_hash(token), now_ts())).fetchone()
        if not row:
            return err(h, 400, "token", "This reset link is not valid or has expired.")
        new_hash = hash_password(password)
        conn.execute("UPDATE users SET pw_hash=? WHERE id=?", (new_hash, row["user_id"]))
        conn.execute("DELETE FROM reset_tokens WHERE user_id=?", (row["user_id"],))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (row["user_id"],))
        respond(h, 200, {"ok": True, "message": "Password updated. Please sign in."})
    finally:
        conn.close()


def unsubscribe(h: Any, ip: str, rate_hit: Any) -> None:
    ok, _ = rate_hit("un:" + ip, 30, 3600)
    if not ok:
        return too_many(h)
    body = h.read_json()
    token = body.get("token")
    if not isinstance(token, str) or not token or len(token) > 100:
        return err(h, 404, "token", "This unsubscribe link is not valid.")
    conn = connect()
    try:
        u = conn.execute("SELECT * FROM users WHERE unsub_token=?", (token,)).fetchone()
        if not u:
            return err(h, 404, "token", "This unsubscribe link is not valid.")
        if u["marketing_opt_in"]:
            set_marketing(conn, u["id"], False, "unsubscribe_link")
        respond(h, 200, {"ok": True, "message": "You are unsubscribed from YupHired marketing emails."})
    finally:
        conn.close()


def account_get(h: Any) -> None:
    conn = connect()
    try:
        u = need_user(h, conn)
        if not u:
            return
        out = public_user(u)
        out["creator_token"] = u["creator_token"]
        respond(h, 200, {"ok": True, "user": out})
    finally:
        conn.close()


def account_marketing(h: Any) -> None:
    conn = connect()
    try:
        u = need_user(h, conn)
        if not u:
            return
        body = h.read_json()
        if not isinstance(body.get("marketing_opt_in"), bool):
            return err(h, 400, "bad_request", "Choose on or off.")
        want = body["marketing_opt_in"]
        if want != bool(u["marketing_opt_in"]):
            set_marketing(conn, u["id"], want, "account_settings")
        u = conn.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
        respond(h, 200, {"ok": True, "user": public_user(u)})
    finally:
        conn.close()


def account_password(h: Any, ip: str, rate_hit: Any) -> None:
    ok, _ = rate_hit("pw:" + ip, 10, 900)
    if not ok:
        return too_many(h)
    conn = connect()
    try:
        u = need_user(h, conn)
        if not u:
            return
        body = h.read_json()
        cur, new = body.get("current_password"), body.get("new_password")
        if not isinstance(cur, str) or not verify_password(cur, u["pw_hash"]):
            return err(h, 403, "credentials", "Your current password is incorrect.")
        problem = password_problem(new, u["email"])
        if problem:
            return err(h, 400, "password", problem)
        conn.execute("UPDATE users SET pw_hash=? WHERE id=?", (hash_password(new), u["id"]))
        keep = tok_hash(parse_cookies(h.headers.get("Cookie") or "").get(SESSION_COOKIE, ""))
        conn.execute("DELETE FROM sessions WHERE user_id=? AND token_hash<>?", (u["id"], keep))
        respond(h, 200, {"ok": True, "message": "Password updated. Other devices were signed out."})
    finally:
        conn.close()


def account_delete(h: Any, ip: str, rate_hit: Any) -> None:
    ok, _ = rate_hit("del:" + ip, 10, 900)
    if not ok:
        return too_many(h)
    conn = connect()
    try:
        u = need_user(h, conn)
        if not u:
            return
        body = h.read_json()
        pw = body.get("password")
        if not isinstance(pw, str) or not verify_password(pw, u["pw_hash"]):
            return err(h, 403, "credentials", "Your password is incorrect, so the account was not deleted.")
        conn.execute("DELETE FROM users WHERE id=?", (u["id"],))  # cascades sessions, resets, consent log
        log("account deleted")
        respond(h, 200, {"ok": True, "message": "Your account and saved data were deleted."}, cookie=cookie_header("", 0))
    finally:
        conn.close()


def account_tracker(h: Any, method: str) -> None:
    conn = connect()
    try:
        u = need_user(h, conn)
        if not u:
            return
        if method in ("GET", "HEAD"):
            try:
                data = json.loads(u["tracker_json"]) if u["tracker_json"] else []
            except Exception:
                data = []
            return respond(h, 200, {"ok": True, "extras": data, "updated_at": u["tracker_updated_at"]})
        body = h.read_json()
        extras = body.get("extras")
        if not isinstance(extras, list) or len(extras) > 500:
            return err(h, 400, "bad_request", "That tracker data could not be saved.")
        clean = []
        for e in extras:
            if isinstance(e, dict):
                clean.append({k: v for k, v in e.items() if isinstance(k, str) and isinstance(v, (str, int, float, bool, type(None)))})
        raw = json.dumps(clean, ensure_ascii=False)
        if len(raw.encode("utf-8")) > MAX_TRACKER_BYTES:
            return err(h, 413, "too_large", "That tracker is too large to sync.")
        conn.execute("UPDATE users SET tracker_json=?, tracker_updated_at=? WHERE id=?", (raw, now_iso(), u["id"]))
        respond(h, 200, {"ok": True})
    finally:
        conn.close()


def account_creator(h: Any, verify_token: Any) -> None:
    conn = connect()
    try:
        u = need_user(h, conn)
        if not u:
            return
        body = h.read_json()
        token = body.get("token")
        if not isinstance(token, str) or len(token) > 2000 or not verify_token(token):
            return err(h, 400, "token", "That access token is not valid.")
        conn.execute("UPDATE users SET creator_token=? WHERE id=?", (token, u["id"]))
        respond(h, 200, {"ok": True})
    finally:
        conn.close()


# ---------- admin ----------
def csv_safe(v: str) -> str:
    return "'" + v if v and v[0] in "=+-@\t\r" else v


def marketing_csv(conn: sqlite3.Connection) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["email", "opted_in_at", "source"])
    for r in conn.execute("SELECT email, opted_in_at, consent_source FROM users WHERE marketing_opt_in=1 AND opted_in_at IS NOT NULL ORDER BY opted_in_at, id"):
        w.writerow([csv_safe(r["email"]), r["opted_in_at"], r["consent_source"] or ""])
    return out.getvalue()


def admin(h: Any, method: str, route: str, ip: str, rate_hit: Any) -> bool:
    expected = (os.environ.get("ADMIN_TOKEN") or "").strip()
    if len(expected) < 24:
        err(h, 404, "not_found", "Not found.")
        return True
    ok, _ = rate_hit("ad:" + ip, 30, 600)
    if not ok:
        too_many(h)
        return True
    hdr = h.headers.get("Authorization") or ""
    given = hdr[7:].strip() if hdr.lower().startswith("bearer ") else ""
    if not given or not hmac.compare_digest(given.encode(), expected.encode()):
        err(h, 401, "auth", "Unauthorized.")
        return True
    conn = connect()
    try:
        if route == "/api/admin/marketing.csv" and method in ("GET", "HEAD"):
            respond(h, 200, {}, content_type="text/csv; charset=utf-8", raw=marketing_csv(conn).encode("utf-8"),
                    extra={"Content-Disposition": 'attachment; filename="yuphired-marketing-optins.csv"'})
        elif route == "/api/admin/stats" and method in ("GET", "HEAD"):
            r = conn.execute("SELECT COUNT(*) AS n, COALESCE(SUM(marketing_opt_in),0) AS m FROM users").fetchone()
            respond(h, 200, {"ok": True, "accounts": r["n"], "marketing_opted_in": r["m"]})
        elif route == "/api/admin/reset-link" and method == "POST":
            if not same_origin_ok(h):
                err(h, 403, "csrf", "Send JSON.")
                return True
            email = normalize_email(h.read_json().get("email"))
            u = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone() if email else None
            if not u:
                err(h, 404, "not_found", "No account with that email.")
                return True
            token = secrets.token_urlsafe(32)
            conn.execute("DELETE FROM reset_tokens WHERE user_id=?", (u["id"],))
            conn.execute("INSERT INTO reset_tokens(token_hash,user_id,expires_at) VALUES(?,?,?)", (tok_hash(token), u["id"], now_ts() + RESET_TTL))
            respond(h, 200, {"ok": True, "path": "/reset.html#t=" + token, "expires_in_seconds": RESET_TTL})
        else:
            err(h, 404, "not_found", "Not found.")
    finally:
        conn.close()
    return True
