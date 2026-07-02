# Security posture

## Encryption in transit
- **Real mode** uses TLS for every outbound channel: SMTP STARTTLS (email),
  HTTPS to Twilio (WhatsApp/voice), HTTPS to the Anthropic API (AI).
- Serve the web app behind TLS in production (nginx/Caddy/ingress). Set the
  session cookie to `https_only=True` in `app/main.py` once behind HTTPS.
- Security headers are sent on every response: `X-Content-Type-Options`,
  `X-Frame-Options`, `Referrer-Policy`, `Strict-Transport-Security`.

## Encryption at rest
- All **communication content** — message bodies, call transcripts, and AI
  summaries on the `interactions` table — is encrypted with **Fernet**
  (AES-128-CBC + HMAC-SHA256) before being written to the database.
- Stored **credentials** (SMTP/Twilio/Google/portal/Claude keys entered on the
  Configuration page) are encrypted the same way under the `secret.*` settings.
- Values are tagged `enc:v1:` so reads transparently detect & decrypt them and
  tolerate legacy plaintext. Decryption happens only at render time.

## Key management
- The key comes from `APP_ENCRYPTION_KEY` (env) or is generated once and stored
  at `data/.enc_key` with `0600` perms.
- **Production:** always set `APP_ENCRYPTION_KEY` from a secrets manager and do
  **not** commit `data/` or `.enc_key` (already in `.gitignore`). Rotating the
  key requires re-encrypting existing rows.

## Sessions & app secret
- Sessions are signed cookies (`SessionMiddleware`) keyed by `APP_SECRET`.
  Set a strong `APP_SECRET` in production.

## Hardening checklist for prod
- [ ] Set `APP_SECRET` and `APP_ENCRYPTION_KEY` from a secrets manager.
- [ ] Terminate TLS; set session cookie `https_only=True`.
- [ ] Put authentication in front of the admin app (the `/oh/<token>` public
      sign-in page is intentionally unauthenticated).
- [ ] Move from SQLite to Postgres with encrypted storage/backups.
- [ ] Add rate limiting on the public open-house endpoint.
