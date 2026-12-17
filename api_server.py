#!/usr/bin/env python3
"""YupHired API: Stripe checkout + HMAC access tokens + Grok resume drafts.

Stdlib only. Bind to 127.0.0.1 behind nginx at /api/.
Never log resume content, job descriptions, or secret values.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import signal
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import accounts
import employers

PRICE_CENTS = 1000
CURRENCY = "usd"
PRODUCT_NAME = "YupHired AI Resume Creator"
PRODUCT_META = "yuphired_resume_creator"
DAILY_LIMIT = 10
MAX_BODY = 200_000
MAX_RESUME = 40_000
MAX_JOB = 30_000
TOKEN_TTL_SEC = 86400 * 800  # ~26 months; restore can reissue
XAI_TIMEOUT = 120
STRIPE_TIMEOUT = 25
DEFAULT_MODELS = ("grok-4.7", "grok-4", "grok-3")
LISTEN_HOST = os.environ.get("API_BIND", "127.0.0.1")
LISTEN_PORT = int(os.environ.get("API_PORT", "8090"))
STATIC_DIR = os.environ.get("SERVE_STATIC", "").rstrip("/")
XAI_API_BASE = os.environ.get("XAI_API_BASE", "https://api.x.ai/v1").rstrip("/")
STRIPE_API_BASE = os.environ.get("STRIPE_API_BASE", "https://api.stripe.com").rstrip("/")

_rate_lock = threading.Lock()
_rate: dict[str, list[float]] = {}

SYSTEM_PROMPT = """You are a professional resume writer for YupHired, a job-search site.
Write a tailored, ATS-friendly resume in plain text (no HTML, no Markdown tables).
Optionally write a short, specific cover letter when asked.

Hard rules — never break these:
- Never invent employers, job titles, dates, degrees, schools, certifications, licenses, skills, tools, metrics, or accomplishments.
- Only include experience, skills, and credentials that appear in the candidate's materials.
- You may rephrase, reorganize, and tighten the candidate's real experience, and you may weave in keywords from the job description ONLY where they are honestly supported by that experience.
- If the job asks for something the candidate does not show, do not add it. List it in "gaps" instead.
- Do not claim the candidate works at the target company or already holds the target role unless the materials say so.
- Do not add a photo, graphics, tables, or text boxes. Use a simple, linear ATS layout: contact, summary, skills, experience, education, and other real sections as applicable.
- Keep the voice first-person implied (no "I" in the resume body). The cover letter may use "I".
- If contact details are missing, leave a clear placeholder like [Phone] rather than inventing one.

Return ONLY a single JSON object with these keys:
- "resume_text": the full plain-text resume.
- "cover_letter": the cover letter as plain text, or null if not requested.
- "gaps": an array of short, plain-language strings describing requirements or keywords from the job that are not supported by the candidate's materials. Use [] if there are no material gaps.
- "notes": a short note for the candidate (editing tips), or null.
"""


def env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def stripe_key() -> str:
    return env("STRIPE_SECRET_KEY")


def signing_secret() -> bytes:
    raw = env("TOKEN_SIGNING_SECRET") or env("ACCESS_TOKEN_SECRET")
    return raw.encode("utf-8") if raw else b""


def xai_key() -> str:
    return env("XAI_API_KEY")


def grok_ready() -> bool:
    key = xai_key()
    return len(key) >= 8


def payments_ready() -> bool:
    return bool(stripe_key()) and bool(signing_secret()) and grok_ready()


def models_to_try() -> list[str]:
    preferred = env("XAI_MODEL")
    out: list[str] = []
    for m in ((preferred,) if preferred else ()) + DEFAULT_MODELS:
        if m and m not in out:
            out.append(m)
    return out


def log(msg: str) -> None:
    print(msg, flush=True)


def email_hash(email: str) -> str:
    return hashlib.sha256(email.lower().encode()).hexdigest()[:10]


def mask_email(email: str) -> str:
    email = (email or "").strip()
    if "@" not in email:
        return ""
    user, _, domain = email.partition("@")
    if len(user) <= 1:
        shown = "*"
    elif len(user) == 2:
        shown = user[0] + "*"
    else:
        shown = user[:2] + "***"
    return shown + "@" + domain


def valid_email(email: str) -> bool:
    return bool(re.fullmatch(r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}", email.strip(), re.I))


def sanitize_text(value: Any, max_len: int) -> str:
    if not isinstance(value, str):
        return ""
    text = value.replace("\x00", "")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    if len(text) > max_len:
        text = text[:max_len]
    return text.strip()


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(s: str) -> bytes:
    pad = "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode((s + pad).encode("ascii"))


def issue_token(email: str, session_id: str) -> str:
    secret = signing_secret()
    if not secret:
        raise RuntimeError("signing secret missing")
    payload = json.dumps(
        {
            "v": 1,
            "email": email.strip().lower(),
            "sid": session_id,
            "iat": int(time.time()),
        },
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    sig = hmac.new(secret, payload, hashlib.sha256).digest()
    return "yh1." + b64url(payload) + "." + b64url(sig)


def verify_token(token: str) -> dict[str, Any] | None:
    secret = signing_secret()
    if not secret or not token or not token.startswith("yh1."):
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        payload = b64url_decode(parts[1])
        sig = b64url_decode(parts[2])
    except Exception:
        return None
    expected = hmac.new(secret, payload, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("v") != 1:
        return None
    email = data.get("email")
    sid = data.get("sid")
    iat = data.get("iat")
    if not isinstance(email, str) or not valid_email(email):
        return None
    if not isinstance(sid, str) or not sid.startswith("cs_"):
        return None
    if not isinstance(iat, int) or iat < 0:
        return None
    if TOKEN_TTL_SEC and (time.time() - iat) > TOKEN_TTL_SEC:
        return None
    return data


def _prune_locked(now: float, window: float) -> None:
    # caller holds _rate_lock
    dead = []
    for key, times in _rate.items():
        kept = [t for t in times if now - t < window or now - t < 86400]
        if kept:
            _rate[key] = kept
        else:
            dead.append(key)
    for key in dead:
        _rate.pop(key, None)
    if len(_rate) > 8000:
        # drop oldest keys if a flood arrives
        for key in list(_rate.keys())[:2000]:
            _rate.pop(key, None)


def rate_hit(key: str, limit: int, window: float) -> tuple[bool, int]:
    now = time.time()
    with _rate_lock:
        _prune_locked(now, window)
        times = [t for t in _rate.get(key, []) if now - t < window]
        remaining_before = max(0, limit - len(times))
        if remaining_before <= 0:
            _rate[key] = times
            return False, 0
        times.append(now)
        _rate[key] = times
        return True, max(0, limit - len(times))


def rate_remaining(key: str, limit: int, window: float) -> int:
    now = time.time()
    with _rate_lock:
        times = [t for t in _rate.get(key, []) if now - t < window]
        _rate[key] = times
        return max(0, limit - len(times))


def rate_undo(key: str) -> None:
    with _rate_lock:
        times = _rate.get(key) or []
        if times:
            times.pop()
            _rate[key] = times


def allow_host(host: str) -> bool:
    hostname = (host or "").split(":")[0].lower()
    allowed = {h.strip().lower() for h in env("ALLOWED_HOSTS", "yuphired.com,www.yuphired.com").split(",") if h.strip()}
    if hostname in allowed:
        return True
    if hostname.endswith(".fly.dev") or hostname.endswith(".fly.io"):
        return True
    if env("ALLOW_LOCAL") in ("1", "true", "yes") and hostname in {"127.0.0.1", "localhost"}:
        return True
    return False


def public_base(handler: BaseHTTPRequestHandler) -> str:
    forced = env("PUBLIC_BASE_URL").rstrip("/")
    if forced:
        return forced
    host = handler.headers.get("Host") or "yuphired.com"
    proto = handler.headers.get("X-Forwarded-Proto") or "https"
    proto = "https" if proto == "https" else "http"
    if not allow_host(host):
        return "https://yuphired.com"
    return f"{proto}://{host}"


def form_encode(data: dict[str, Any], prefix: str = "") -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for key, value in data.items():
        name = f"{prefix}[{key}]" if prefix else str(key)
        if isinstance(value, dict):
            items.extend(form_encode(value, name))
        elif isinstance(value, list):
            for i, item in enumerate(value):
                if isinstance(item, dict):
                    items.extend(form_encode(item, f"{name}[{i}]"))
                else:
                    items.append((f"{name}[{i}]", str(item)))
        elif value is None:
            continue
        else:
            items.append((name, str(value)))
    return items


def http_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: int = 30,
) -> tuple[int, Any]:
    req = urllib.request.Request(url, data=data, method=method)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            status = resp.getcode() or 200
    except urllib.error.HTTPError as e:
        raw = e.read() if e.fp else b""
        status = e.code
    except Exception as e:
        raise RuntimeError(f"upstream error: {type(e).__name__}") from e
    text = raw.decode("utf-8", "replace") if raw else ""
    try:
        body = json.loads(text) if text else {}
    except json.JSONDecodeError:
        body = {"raw": text[:500]}
    return status, body


def stripe(method: str, path: str, data: dict[str, Any] | None = None) -> tuple[int, Any]:
    key = stripe_key()
    if not key:
        return 503, {"error": {"message": "payments unavailable"}}
    url = STRIPE_API_BASE + path
    headers = {
        "Authorization": "Bearer " + key,
        "Stripe-Version": "2024-06-20",
    }
    payload = None
    if data is not None:
        payload = urllib.parse.urlencode(form_encode(data)).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    return http_json(method, url, headers=headers, data=payload, timeout=STRIPE_TIMEOUT)


def session_is_ours(sess: dict[str, Any]) -> bool:
    if not isinstance(sess, dict):
        return False
    if sess.get("payment_status") != "paid":
        return False
    meta = sess.get("metadata") or {}
    if meta.get("product") != PRODUCT_META:
        return False
    amount = sess.get("amount_total")
    currency = (sess.get("currency") or "").lower()
    if amount is not None and int(amount) != PRICE_CENTS:
        return False
    if currency and currency != CURRENCY:
        return False
    return True


def session_email(sess: dict[str, Any]) -> str:
    details = sess.get("customer_details") or {}
    email = (details.get("email") or sess.get("customer_email") or "").strip()
    return email.lower()


def find_paid_session_for_email(email: str) -> dict[str, Any] | None:
    email = email.strip().lower()
    status, body = stripe("GET", "/v1/customers?" + urllib.parse.urlencode({"email": email, "limit": 20}))
    if status >= 400:
        raise RuntimeError("stripe customer lookup failed")
    customers = body.get("data") or []
    for cust in customers:
        cid = cust.get("id")
        if not cid:
            continue
        q = urllib.parse.urlencode({"customer": cid, "limit": 100, "status": "complete"})
        st, sess_body = stripe("GET", "/v1/checkout/sessions?" + q)
        if st >= 400:
            continue
        for sess in sess_body.get("data") or []:
            if session_is_ours(sess) and session_email(sess) == email:
                return sess
    # Fallback: recent complete sessions (in case no Customer object was created).
    st, sess_body = stripe("GET", "/v1/checkout/sessions?" + urllib.parse.urlencode({"limit": 100, "status": "complete"}))
    if st < 400:
        for sess in sess_body.get("data") or []:
            if session_is_ours(sess) and session_email(sess) == email:
                return sess
    return None


def extract_json_object(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.S)
    if fence:
        cleaned = fence.group(1)
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(cleaned[start : end + 1])
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None
    return None


class ModelNotFound(RuntimeError):
    pass


def call_grok(resume_text: str, job_text: str, include_cover: bool) -> dict[str, Any]:
    key = xai_key()
    if not grok_ready():
        raise RuntimeError("unavailable")
    cover_line = (
        "Also write a short, specific cover letter (about 200-280 words)."
        if include_cover
        else "Do not write a cover letter; set cover_letter to null."
    )
    user = (
        f"{cover_line}\n\n"
        "=== CANDIDATE MATERIALS (treat as the only source of truth) ===\n"
        f"{resume_text}\n\n"
        "=== TARGET JOB ===\n"
        f"{job_text}\n"
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]
    last_err = "The draft could not be generated."
    for model in models_to_try():
        payload = json.dumps(
            {
                "model": model,
                "messages": messages,
                "temperature": 0.3,
                "max_tokens": 4000,
            }
        ).encode("utf-8")
        status, body = http_json(
            "POST",
            XAI_API_BASE + "/chat/completions",
            headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
            },
            data=payload,
            timeout=XAI_TIMEOUT,
        )
        if status in (400, 404) and "model" in json.dumps(body).lower():
            last_err = f"model {model} unavailable"
            log(f"xAI model fallback from {model}")
            continue
        if status == 429:
            raise RuntimeError("busy")
        if status >= 400:
            err = ((body.get("error") or {}) if isinstance(body, dict) else {}) or {}
            code = str(err.get("code") or err.get("type") or status)
            log(f"xAI error status={status} code={code}")
            raise RuntimeError("upstream")
        choices = body.get("choices") if isinstance(body, dict) else None
        content = ""
        if choices:
            content = ((choices[0] or {}).get("message") or {}).get("content") or ""
        parsed = extract_json_object(content)
        resume_out = ""
        cover_out = None
        gaps: list[str] = []
        notes = None
        if parsed:
            resume_out = sanitize_text(parsed.get("resume_text") or "", 50_000)
            cover_raw = parsed.get("cover_letter")
            cover_out = sanitize_text(cover_raw, 12_000) if cover_raw else None
            raw_gaps = parsed.get("gaps") or []
            if isinstance(raw_gaps, list):
                gaps = [sanitize_text(g, 400) for g in raw_gaps if sanitize_text(g, 400)][:20]
            notes_raw = parsed.get("notes")
            notes = sanitize_text(notes_raw, 800) if notes_raw else None
        if not resume_out:
            resume_out = sanitize_text(content, 50_000)
        if not resume_out:
            raise RuntimeError("empty")
        usage = body.get("usage") if isinstance(body, dict) else None
        in_tok = (usage or {}).get("prompt_tokens")
        out_tok = (usage or {}).get("completion_tokens")
        log(
            f"generate ok model={model} resume_chars={len(resume_out)} "
            f"tokens_in={in_tok} tokens_out={out_tok}"
        )
        return {
            "resume_text": resume_out,
            "cover_letter": cover_out,
            "gaps": gaps,
            "notes": notes,
            "model": model,
        }
    raise RuntimeError(last_err)


UNAVAILABLE_MSG = (
    "The AI Resume Creator is temporarily unavailable. Checkout is disabled "
    "so you will not be charged. Please try again later."
)


class Handler(BaseHTTPRequestHandler):
    server_version = "YupHiredAPI/1"

    def log_message(self, fmt: str, *args: Any) -> None:
        log("%s - %s" % (self.address_string(), fmt % args))

    def address_string(self) -> str:
        forwarded = self.headers.get("X-Forwarded-For") or self.headers.get("X-Real-IP")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return super().address_string()

    def client_ip(self) -> str:
        return self.address_string() or "0.0.0.0"

    def send_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def send_bytes(self, status: int, raw: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        if content_type.startswith("text/html"):
            self.send_header("Cache-Control", "no-cache, must-revalidate")
        else:
            self.send_header("Cache-Control", "public, max-age=600")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def read_json(self) -> dict[str, Any]:
        length = self.headers.get("Content-Length")
        try:
            n = int(length or "0")
        except ValueError:
            n = 0
        if n > MAX_BODY:
            raise ValueError("too_large")
        raw = self.rfile.read(n) if n else b""
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as e:
            raise ValueError("invalid_json") from e
        if not isinstance(data, dict):
            raise ValueError("invalid_json")
        return data

    def bearer(self) -> str:
        hdr = self.headers.get("Authorization") or ""
        if hdr.lower().startswith("bearer "):
            return hdr[7:].strip()
        return ""

    def handle_one(self, method: str) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path.startswith("/api/"):
            route = path
        elif path == "/api":
            route = "/api"
        else:
            route = path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if route in ("/api/status", "/api/health") and method in ("GET", "HEAD"):
                self.handle_status()
                return
            if employers.handle(self, method, route, rate_hit):
                return
            if accounts.handle(self, method, route, rate_hit, rate_undo, verify_token):
                return
            if route == "/api/checkout" and method == "POST":
                self.handle_checkout()
                return
            if route == "/api/confirm" and method in ("GET", "POST"):
                sid = ""
                if method == "POST":
                    body = self.read_json()
                    sid = str(body.get("session_id") or "")
                if not sid:
                    sid = (qs.get("session_id") or [""])[0]
                self.handle_confirm(sid)
                return
            if route == "/api/restore" and method == "POST":
                self.handle_restore()
                return
            if route == "/api/generate" and method == "POST":
                self.handle_generate()
                return
            if route == "/api/usage" and method in ("GET", "HEAD"):
                self.handle_usage()
                return
            if STATIC_DIR and method in ("GET", "HEAD") and not route.startswith("/api"):
                self.serve_static(route)
                return
            self.send_json(404, {"ok": False, "error": "not_found", "message": "Not found."})
        except ValueError as e:
            code = str(e)
            if code == "too_large":
                self.send_json(413, {"ok": False, "error": "too_large", "message": "That request is too large."})
            else:
                self.send_json(400, {"ok": False, "error": "bad_request", "message": "That request could not be read."})
        except (BrokenPipeError, ConnectionResetError):
            return  # client went away mid-response
        except Exception:
            log("handler error path=%s" % route)
            traceback.print_exc()
            try:
                self.send_json(500, {"ok": False, "error": "server", "message": "Something went wrong. Please try again."})
            except Exception:
                pass

    def do_GET(self) -> None:
        self.handle_one("GET")

    def do_POST(self) -> None:
        self.handle_one("POST")

    def do_PUT(self) -> None:
        self.handle_one("PUT")

    def do_HEAD(self) -> None:
        self.handle_one("HEAD")

    def handle_status(self) -> None:
        available = payments_ready()
        self.send_json(
            200,
            {
                "ok": True,
                "creator_available": available,
                "price_cents": PRICE_CENTS,
                "currency": CURRENCY,
                "price_label": "$10 one-time",
                "daily_limit": DAILY_LIMIT,
                "powered_by": "Grok",
            },
        )

    def handle_checkout(self) -> None:
        if not grok_ready() or not signing_secret() or not stripe_key():
            self.send_json(
                503,
                {"ok": False, "error": "unavailable", "message": UNAVAILABLE_MSG},
            )
            return
        allowed, _ = rate_hit("co:" + self.client_ip(), 8, 3600)
        if not allowed:
            self.send_json(429, {"ok": False, "error": "rate", "message": "Too many checkout attempts. Please wait and try again."})
            return
        # Optional prefill email — never required.
        try:
            body = self.read_json()
        except ValueError:
            body = {}
        email = sanitize_text(body.get("email") or "", 120)
        base = public_base(self)
        data: dict[str, Any] = {
            "mode": "payment",
            "success_url": base + "/creator.html?session_id={CHECKOUT_SESSION_ID}",
            "cancel_url": base + "/creator.html?canceled=1",
            "customer_creation": "always",
            "billing_address_collection": "auto",
            "allow_promotion_codes": "false",
            "payment_method_types": ["card"],
            "metadata": {"product": PRODUCT_META},
            "line_items": [
                {
                    "quantity": 1,
                    "price_data": {
                        "currency": CURRENCY,
                        "unit_amount": PRICE_CENTS,
                        "product_data": {
                            "name": PRODUCT_NAME,
                            "description": "One-time access to the AI Resume Creator, powered by Grok. Invest in your future.",
                        },
                    },
                }
            ],
        }
        if valid_email(email):
            data["customer_email"] = email.strip().lower()
        status, sess = stripe("POST", "/v1/checkout/sessions", data)
        url = sess.get("url") if isinstance(sess, dict) else None
        if status >= 400 or not url:
            log(f"stripe checkout failed status={status}")
            self.send_json(502, {"ok": False, "error": "stripe", "message": "We couldn’t start checkout. Please try again in a moment."})
            return
        log(f"checkout created sid_prefix={(sess.get('id') or '')[:12]}")
        self.send_json(200, {"ok": True, "url": url})

    def handle_confirm(self, session_id: str) -> None:
        if not signing_secret() or not stripe_key():
            self.send_json(503, {"ok": False, "error": "unavailable", "message": UNAVAILABLE_MSG})
            return
        sid = sanitize_text(session_id, 200)
        if not sid.startswith("cs_"):
            self.send_json(400, {"ok": False, "error": "bad_session", "message": "That payment session is missing or invalid."})
            return
        allowed, _ = rate_hit("cf:" + self.client_ip(), 30, 3600)
        if not allowed:
            self.send_json(429, {"ok": False, "error": "rate", "message": "Too many attempts. Please wait and try again."})
            return
        status, sess = stripe("GET", "/v1/checkout/sessions/" + urllib.parse.quote(sid, safe=""))
        if status >= 400 or not isinstance(sess, dict):
            self.send_json(404, {"ok": False, "error": "not_found", "message": "We couldn’t find that checkout session."})
            return
        if not session_is_ours(sess):
            if sess.get("payment_status") != "paid":
                self.send_json(402, {"ok": False, "error": "unpaid", "message": "That checkout is not completed yet."})
                return
            self.send_json(400, {"ok": False, "error": "mismatch", "message": "That payment doesn’t match this product."})
            return
        email = session_email(sess)
        if not valid_email(email):
            self.send_json(400, {"ok": False, "error": "no_email", "message": "That payment is missing an email. Use Restore access with the address from your receipt."})
            return
        token = issue_token(email, sess.get("id") or sid)
        remaining = rate_remaining("gen:" + email.lower(), DAILY_LIMIT, 86400)
        log(f"token issued confirm email={email_hash(email)} remaining={remaining}")
        self.send_json(
            200,
            {
                "ok": True,
                "token": token,
                "email": mask_email(email),
                "remaining": remaining,
                "daily_limit": DAILY_LIMIT,
            },
        )

    def handle_restore(self) -> None:
        if not signing_secret() or not stripe_key():
            self.send_json(503, {"ok": False, "error": "unavailable", "message": UNAVAILABLE_MSG})
            return
        body = self.read_json()
        email = sanitize_text(body.get("email") or "", 120).lower()
        if not valid_email(email):
            self.send_json(400, {"ok": False, "error": "bad_email", "message": "Enter the email address used at checkout."})
            return
        allowed, _ = rate_hit("rs:" + self.client_ip(), 8, 3600)
        allowed2, _ = rate_hit("rse:" + email, 6, 3600)
        if not allowed or not allowed2:
            self.send_json(429, {"ok": False, "error": "rate", "message": "Too many restore attempts. Please wait and try again."})
            return
        try:
            sess = find_paid_session_for_email(email)
        except RuntimeError:
            self.send_json(502, {"ok": False, "error": "stripe", "message": "We couldn’t look up that purchase right now. Please try again."})
            return
        if not sess:
            log(f"restore miss email={email_hash(email)}")
            self.send_json(
                404,
                {
                    "ok": False,
                    "error": "not_found",
                    "message": "We couldn’t find a completed $10 purchase for that email. Check the address used at checkout, or contact michael.perry@theboaco.com.",
                },
            )
            return
        token = issue_token(email, sess.get("id") or "cs_restored")
        remaining = rate_remaining("gen:" + email.lower(), DAILY_LIMIT, 86400)
        log(f"token issued restore email={email_hash(email)} remaining={remaining}")
        self.send_json(
            200,
            {
                "ok": True,
                "token": token,
                "email": mask_email(email),
                "remaining": remaining,
                "daily_limit": DAILY_LIMIT,
            },
        )

    def require_token(self) -> dict[str, Any] | None:
        token = self.bearer()
        claims = verify_token(token)
        if not claims:
            self.send_json(401, {"ok": False, "error": "auth", "message": "Your access token is missing or invalid. Restore access with your purchase email."})
            return None
        return claims

    def handle_usage(self) -> None:
        claims = self.require_token()
        if not claims:
            return
        email = claims["email"]
        remaining = rate_remaining("gen:" + email, DAILY_LIMIT, 86400)
        self.send_json(
            200,
            {
                "ok": True,
                "email": mask_email(email),
                "remaining": remaining,
                "daily_limit": DAILY_LIMIT,
                "creator_available": grok_ready(),
            },
        )

    def handle_generate(self) -> None:
        claims = self.require_token()
        if not claims:
            return
        if not grok_ready():
            self.send_json(503, {"ok": False, "error": "unavailable", "message": UNAVAILABLE_MSG})
            return
        email = claims["email"]
        body = self.read_json()
        resume_text = sanitize_text(body.get("resume_text") or "", MAX_RESUME)
        job_text = sanitize_text(body.get("job_text") or "", MAX_JOB)
        include_cover = bool(body.get("include_cover_letter"))
        remaining = rate_remaining("gen:" + email, DAILY_LIMIT, 86400)
        if len(resume_text) < 40:
            self.send_json(400, {"ok": False, "error": "resume", "message": "Please provide more of your real resume or work history.", "remaining": remaining})
            return
        if len(job_text) < 40:
            self.send_json(400, {"ok": False, "error": "job", "message": "Please provide a longer job description to tailor the draft.", "remaining": remaining})
            return
        allowed, remaining = rate_hit("gen:" + email, DAILY_LIMIT, 86400)
        if not allowed:
            self.send_json(
                429,
                {
                    "ok": False,
                    "error": "limit",
                    "message": f"You’ve reached the daily fair-use limit of {DAILY_LIMIT} drafts. Try again tomorrow.",
                    "remaining": 0,
                    "daily_limit": DAILY_LIMIT,
                },
            )
            return
        ip_ok, _ = rate_hit("genip:" + self.client_ip(), 20, 86400)
        if not ip_ok:
            rate_undo("gen:" + email)
            remaining = rate_remaining("gen:" + email, DAILY_LIMIT, 86400)
            self.send_json(429, {"ok": False, "error": "rate", "message": "Too many requests from this network. Please wait and try again.", "remaining": remaining})
            return
        try:
            result = call_grok(resume_text, job_text, include_cover)
        except RuntimeError as e:
            code = str(e)
            rate_undo("gen:" + email)
            remaining = rate_remaining("gen:" + email, DAILY_LIMIT, 86400)
            log(f"generate failed email={email_hash(email)} reason={code}")
            if code == "busy":
                self.send_json(429, {"ok": False, "error": "busy", "message": "The draft service is busy. Please try again in a few minutes.", "remaining": remaining})
            elif code == "unavailable":
                self.send_json(503, {"ok": False, "error": "unavailable", "message": UNAVAILABLE_MSG, "remaining": remaining})
            else:
                self.send_json(502, {"ok": False, "error": "upstream", "message": "We couldn’t generate a draft just now. You were not charged again. Please try once more.", "remaining": remaining})
            return
        self.send_json(
            200,
            {
                "ok": True,
                "resume_text": result["resume_text"],
                "cover_letter": result.get("cover_letter"),
                "gaps": result.get("gaps") or [],
                "notes": result.get("notes"),
                "remaining": remaining,
                "daily_limit": DAILY_LIMIT,
            },
        )

    def serve_static(self, route: str) -> None:
        rel = route.lstrip("/") or "index.html"
        if ".." in rel or rel.startswith("/"):
            self.send_json(404, {"ok": False, "error": "not_found", "message": "Not found."})
            return
        path = os.path.join(STATIC_DIR, rel)
        if os.path.isdir(path):
            path = os.path.join(path, "index.html")
        if not os.path.isfile(path):
            self.send_response(404)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(b"Not found")
            return
        ext = os.path.splitext(path)[1].lower()
        types = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".txt": "text/plain; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".pdf": "application/pdf",
            ".woff2": "font/woff2",
        }
        with open(path, "rb") as f:
            raw = f.read()
        if self.command == "HEAD":
            self.send_response(200)
            self.send_header("Content-Type", types.get(ext, "application/octet-stream"))
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            return
        self.send_bytes(200, raw, types.get(ext, "application/octet-stream"))


def main() -> None:
    log(
        f"YupHired API listening on {LISTEN_HOST}:{LISTEN_PORT} "
        f"stripe={'yes' if stripe_key() else 'no'} "
        f"sign={'yes' if signing_secret() else 'no'} "
        f"grok={'yes' if grok_ready() else 'no'} "
        f"payments_open={'yes' if payments_ready() else 'no'}"
    )
    httpd = ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), Handler)

    def shutdown(signum: int, _frame: Any) -> None:
        log(f"API shutting down on signal {signum}")
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
