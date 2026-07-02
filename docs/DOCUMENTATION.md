# EstateAI — Technical Documentation

EstateAI is a single-process **FastAPI** web application that acts as an
assistant/CRM for a real-estate agent: it plans the day, manages listings and
contacts, captures open-house leads, generates documents, and automates
outreach across **email, WhatsApp, and voice** — each channel independently
switchable between *mock* and *real*.

The app is designed to run **fully locally with zero external accounts**. With
no API keys, AI features fall back to deterministic templates and all
communications are simulated and logged. It "goes live" purely through the
in-app **Configuration** page — no code changes required.

- **Language / runtime:** Python (developed on 3.14; works on 3.10+)
- **Framework:** FastAPI + Starlette, served by Uvicorn
- **Storage:** SQLite via the stdlib `sqlite3` (no ORM)
- **UI:** Server-rendered Jinja2 templates + HTMX + Tailwind (CDN) + Drawflow
- **Encryption:** Fernet (AES-128-CBC + HMAC-SHA256) from `cryptography`

---

## 1. Architecture

```
                         ┌─────────────────────────────┐
   Browser (HTMX/Tailwind)│        FastAPI app          │
        ▲   │             │  (app/main.py — entrypoint) │
        │   ▼             │                             │
   ┌─────────────┐  routers│  ┌───────────────────────┐ │
   │ Jinja2 views│◄────────┼─►│  app/routers/*.py     │ │  18 routers
   └─────────────┘         │  └──────────┬────────────┘ │
                           │             ▼              │
                           │  ┌───────────────────────┐ │
                           │  │  app/services/*.py    │ │  business logic
                           │  │  automation, workflow │ │
                           │  │  engine, templates,   │ │
                           │  │  matching, import     │ │
                           │  └──────┬─────────┬──────┘ │
                           │         ▼         ▼        │
                 ┌─────────┴──┐ ┌──────────┐ ┌─────────┴───────┐
                 │ app/ai/    │ │ app/     │ │ app/integrations│
                 │ assistant  │ │ database │ │ email/whatsapp/ │
                 │ (Claude or │ │ (sqlite3)│ │ voice/docs/MLS  │
                 │  fallback) │ └──────────┘ │  mock | real    │
                 └────────────┘              └─────────────────┘
```

Key idea: **the provider layer is swappable at runtime.** Each channel reads its
`mock`/`real` mode and credentials from the `settings` table (populated by the
Configuration page), so the same code path runs in demo or production.

### Directory layout

| Path | Responsibility |
|------|----------------|
| `app/main.py` | FastAPI app, middleware (sessions, security headers), static mounts, background scheduler, router registration, 404 handler |
| `app/config.py` | Settings + minimal `.env` loader; `secret()` resolves UI-entered (encrypted) creds over env vars |
| `app/database.py` | `sqlite3` connection, schema bootstrap + migrations, CRUD helpers, settings key/value store |
| `app/security.py` | At-rest encryption (Fernet); `encrypt`/`decrypt` with `enc:v1:` tagging and plaintext tolerance |
| `app/seed.py` | Seeds demo data + default templates on first run |
| `app/routers/*.py` | HTTP endpoints, one router per domain area (18 total) |
| `app/services/*.py` | Business logic: automation, workflow engine, templates, email rendering, history, imports, connections |
| `app/integrations/*.py` | Channel/provider adapters (email, WhatsApp, voice, docs, listing portals), inbound email polling, diagnostics |
| `app/ai/assistant.py` | Day planning, drafting, summarizing, interest matching, intent parsing (Claude when keyed, else templates) |
| `app/web/templates.py` | Jinja2 environment + `render()` helper |
| `app/templates/*.html` | Server-rendered pages |
| `app/static/styles.css` | App styles |
| `data/` | Runtime only (SQLite DB, uploads, `.enc_key`) — **git-ignored** |

---

## 2. Request lifecycle

1. **Startup (`lifespan`)** — `seed.seed()` bootstraps the schema and demo data,
   then a background `asyncio` task (`_scheduler_loop`) starts.
2. **Middleware** — `SessionMiddleware` (signed cookies keyed by `APP_SECRET`)
   and a `security_headers` middleware add `X-Content-Type-Options`,
   `X-Frame-Options`, `Referrer-Policy`, and `Strict-Transport-Security` to
   every response.
3. **Routers** — 18 routers are registered; most render Jinja2 pages and many
   respond to HTMX partial requests.
4. **Static** — `/static` serves CSS/assets; `/uploads` serves property photos
   from `data/uploads`.

### Background scheduler
`_scheduler_loop` ticks every **60 seconds** and:
- runs any workflows that are **due** (`workflow_engine.due_workflows`), and
- **polls inbound email** if inbound email is enabled.
The loop is wrapped so an exception in one tick never kills the scheduler.
Scheduled workflows therefore only run while the app process is running.

---

## 3. Routers / URL map

All routers live in `app/routers/`. Prefixes and approximate endpoint counts:

| Prefix | Router | Endpoints | Purpose |
|--------|--------|:---------:|---------|
| `/` | `dashboard` | 1 | AI day plan, KPIs, hot leads, today's tasks, activity |
| `/properties` | `properties` | 9 | Listing CRUD, photos, syndication, view/lead monitoring |
| `/customers` | `customers` | 9 | Buyers/renters, preferences, AI match & send |
| `/sellers` | `sellers` | 6 | Seller tracking + updates |
| `/interactions` | `interactions` | 5 | Email/WhatsApp/voice log, transcripts, AI summaries, simulate inbound |
| `/openhouse` | `openhouse` | 5 | Open-house scheduling, public token, portal sync |
| `/documents` | `documents` | 6 | Generate proposals from templates; document repository |
| `/templates` | `templates_router` | 4 | Editable comms/document template library |
| `/tasks` | `tasks` | 4 | Kanban board (todo / in_progress / done) |
| `/assistant` | `assistant_router` | 3 | Natural-language assistant (answer or create work) |
| `/workflows` | `workflows` | 7 | Drawflow-based workflow builder + runs |
| `/config` | `config_router` | 5 | Per-channel on/off + mock/real, encrypted credentials |
| `/automation` | `automation_router` | 3 | Follow-ups, syndication, listing monitoring |
| `/connections` | `connections` | 5 | Generic outbound HTTP connection registry + test |
| `/campaigns` | `campaigns` | 3 | Multi-recipient outreach campaigns |
| `/social` | `social` | 5 | Social accounts + posting (mock/real) |
| `/webhooks` | `webhooks` | 2 | Inbound webhook receivers |
| *(none)* | `public` | 3 | Unauthenticated open-house sign-in `/oh/<token>` + thanks |

> The public open-house sign-in page (`/oh/<token>`) is **intentionally
> unauthenticated** so leads can sign in from a shared link/QR. Put auth in
> front of everything else before exposing the admin app.

---

## 4. Data model (SQLite)

Schema is created idempotently in `app/database.py` (`SCHEMA` + `_migrate`).
All timestamps are ISO-8601 UTC strings. Core tables:

| Table | Notes |
|-------|-------|
| `settings` | Key/value store. Channel modes and **encrypted credentials** live here under `secret.*` keys |
| `properties` | Listings; `status` draft→active→pending→sold→withdrawn; `listed_on` records synced portals |
| `property_images` | Gallery images (`/uploads/<file>` or external URL) |
| `sellers` | Seller contacts; `status` prospect→signed→active→closed |
| `customers` | Buyers/renters + interest preferences (price/beds/city/type), opt-ins, lifecycle status |
| `interactions` | Every message/transcript; `channel`, `direction`, `mode`, AI `summary`; **body/summary encrypted at rest** |
| `open_houses` | Scheduling + `public_token` for the public signup URL; portal sync fields |
| `openhouse_signups` | Captured leads from the public page; `processed` flags auto follow-up |
| `documents` | Generated proposals/notes; optional `external_url` (Google Doc) |
| `tasks` | Kanban work; `category`, `priority`, `status`, `assigned_to`, `created_by` |
| `feedback` | Post-tour / open-house feedback + rating |
| `assistant_messages` | Assistant chat history + `meta` JSON of actions taken |
| `social_accounts` | Social integrations; `access_token` **encrypted**; per-account mode |
| `connections` | Generic outbound HTTP connections; `auth_secret` **encrypted** |
| `workflows` | Drawflow `definition` JSON, `trigger_type`, `schedule`, enable flag |
| `workflow_runs` | Execution log per workflow |
| `templates` | Comms/document templates with `{{placeholders}}`; system defaults |

The data layer is deliberately small and isolated in `database.py`, making a
future swap to Postgres straightforward.

---

## 5. Integration / provider layer

`app/integrations/` adapts each channel. Every provider checks its mode:

- **`mock`** (default) — no external calls; the action is simulated and fully
  logged (with a synthetic transcript for voice).
- **`real`** — uses TLS transports: SMTP STARTTLS (email), HTTPS to Twilio
  (WhatsApp/voice), HTTPS to listing portals and the Anthropic API.

Providers/channels covered: **email**, **WhatsApp (Twilio)**, **voice
(Twilio)**, **documents (Google Docs service account)**, and **listing portals
(MLS / Zillow / realtor.com)**. `connections.py` additionally lets you register
arbitrary outbound HTTP endpoints with several auth schemes.

### Inbound triage
Inbound email/WhatsApp messages are classified for real-estate relevance;
only relevant messages get an auto-reply, and everything is logged. Trigger it
manually via **Interactions → Simulate inbound**, or let the scheduler poll.

---

## 6. AI assistant

`app/ai/assistant.py` provides day planning, message drafting, long-conversation
summarization, customer↔listing interest matching, and plain-language intent
parsing (so "email my hot leads about the new Maple St listing" becomes concrete
actions/tasks).

- **With `ANTHROPIC_API_KEY`** (set via env or the Config page) it calls Claude
  (`ANTHROPIC_MODEL`, default `claude-opus-4-8`) over HTTPS.
- **Without a key** (`config.ai_enabled()` is False) it uses deterministic
  template-based fallbacks so every feature still works offline.

---

## 7. Security

See [`../SECURITY.md`](../SECURITY.md) for the full posture. Highlights:

- **Encryption at rest** — interaction bodies/transcripts/summaries and stored
  credentials are Fernet-encrypted, tagged `enc:v1:`, and decrypted only at
  render time. Legacy plaintext is tolerated.
- **Key management** — the encryption key comes from `APP_ENCRYPTION_KEY` (env)
  or is generated once into `data/.enc_key` with `0600` perms. **In production,
  always supply `APP_ENCRYPTION_KEY` from a secrets manager.** Rotating the key
  requires re-encrypting existing rows.
- **No secrets in the repo** — `data/`, `.env`, `*.db`, and `.enc_key` are
  git-ignored. Credentials entered in the UI are encrypted into the DB, never
  written to source. See the installation guide for generating keys.
- **Sessions** — signed cookies keyed by `APP_SECRET` (set a strong value in
  prod). Set the session cookie `https_only=True` in `app/main.py` once behind
  TLS.
- **Transport** — run behind TLS (nginx/Caddy/ingress) in production.

---

## 8. Configuration reference

Environment variables (see `.env.example`). Everything works with none of them
set; provide only what you want to activate.

| Variable | Default | Purpose |
|----------|---------|---------|
| `APP_SECRET` | `dev-secret-change-me` | Session cookie signing key — **set in prod** |
| `APP_HOST` / `APP_PORT` | `127.0.0.1` / `8000` | Bind address |
| `DATABASE_PATH` | `./data/realestate.db` | SQLite file location |
| `APP_ENCRYPTION_KEY` | *(auto-generated to `data/.enc_key`)* | Fernet key for at-rest encryption — **set in prod** |
| `ANTHROPIC_API_KEY` | *(empty)* | Enables Claude; empty → template fallback |
| `ANTHROPIC_MODEL` | `claude-opus-4-8` | Claude model id |
| `SMTP_HOST/PORT/USER/PASSWORD/FROM` | *(empty)* | Real email |
| `TWILIO_ACCOUNT_SID/AUTH_TOKEN/WHATSAPP_FROM/VOICE_FROM` | *(empty)* | Real WhatsApp/voice |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | *(empty)* | Path to Google Docs service-account JSON |
| `MLS_API_KEY` / `ZILLOW_API_KEY` / `REALTOR_API_KEY` | *(empty)* | Listing portal syndication |

> Credentials entered on the **Configuration** page override env vars and are
> stored **encrypted** in the `settings` table (`secret.*` keys). Prefer the UI
> for real credentials; use env only for `APP_SECRET`/`APP_ENCRYPTION_KEY` and
> local dev convenience.

---

## 9. Extending the app

- **Add a page/feature:** create a router in `app/routers/`, register it in the
  loop in `app/main.py`, add a Jinja2 template, and put logic in `app/services/`.
- **Add a channel/provider:** implement it in `app/integrations/` following the
  `mock`/`real` pattern and read its mode/credentials via `config.secret(...)`.
- **Change storage:** all SQL is confined to `app/database.py`; swap the
  connection factory to move to Postgres.
- **Reset demo data:** stop the app and delete `data/realestate.db`; it will be
  re-seeded on next start.

---

See [`INSTALLATION.md`](INSTALLATION.md) for setup, key generation, and
deployment.
