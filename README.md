# YupHired (Fly.io)

Static nginx site plus a background job-refresh loop and a small Python API
in the same container (app `yuphired`, no extra machines).
Page source of truth: `/workspace/yuphired-mockup/`. Copy HTML/CSS/JS/SVG into
`public/` (exclude `shots/`) before deploying. `public/jobs.json` is a generated
seed; the running app refreshes it about every six hours.

The `/api/` routes power the $10 AI Resume Creator (Stripe Checkout + Grok).
Secrets belong in Fly, never in the repo or client JavaScript.

Do not add machines or apps (org is at the 3-machine limit). Deploy with:

    PATH="/home/box/.fly/bin:$PATH"
    fly deploy --ha=false --remote-only --update-only --depot=false

Fly secrets (never put keys in the repo or client JS):

    fly secrets set USAJOBS_API_KEY=... USAJOBS_EMAIL=...
    fly secrets set ADZUNA_APP_ID=... ADZUNA_APP_KEY=...
    fly secrets set STRIPE_SECRET_KEY=... TOKEN_SIGNING_SECRET=...
    fly secrets set XAI_API_KEY=...

If `XAI_API_KEY` is missing, checkout is disabled so nobody can pay for a
draft that cannot be generated. Set a live Stripe secret (`sk_live_...`) only
when you are ready to charge real cards; the current key is test-mode.

## Accounts and marketing list

`accounts.py` (imported by `api_server.py`) provides free job-seeker accounts:
`/api/auth/{signup,login,logout,me,forgot,reset}`, `/api/account[...]`,
`/api/unsubscribe`, and admin endpoints `/api/admin/{marketing.csv,stats,reset-link}`.

- Data: SQLite at `/data/yuphired.db` on Fly volume `yuphired_data` (1 GB, dfw,
  mounted via `[mounts]` in fly.toml; encrypted, 5-day snapshots).
  Tables: users, sessions, reset_tokens, consent_log.
- Passwords: scrypt (N=2^15, r=8, p=1, per-user salt). Sessions: random token in an
  HttpOnly/Secure/SameSite=Lax cookie `yh_session`; only its SHA-256 is stored.
- Marketing consent is opt-in only (checkbox unchecked by default); the export
  (`./export_marketing.sh`) lists only opted-in users. Secret `ADMIN_TOKEN` guards the
  admin endpoints; a copy is in `.admin_token` (chmod 600, not in git).
- Not built yet: email verification and password-reset emails (no sending service).
  Support can mint a one-time reset link with `POST /api/admin/reset-link`.
- Deploying with a volume: never `fly scale count`; keep `--update-only --ha=false`.
