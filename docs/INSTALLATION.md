# EstateAI — Installation & Setup Guide

This guide covers running EstateAI locally, going to production, generating
encryption keys, and troubleshooting. EstateAI runs **fully offline in mock
mode with no API keys** — you can be up in under a minute.

- [1. Prerequisites](#1-prerequisites)
- [2. Get the code](#2-get-the-code)
- [3. Quick start (one command)](#3-quick-start-one-command)
- [4. Manual install](#4-manual-install)
- [5. First run & demo data](#5-first-run--demo-data)
- [6. Configuration (going live)](#6-configuration-going-live)
- [7. Generating keys & secrets](#7-generating-keys--secrets)
- [8. Production deployment](#8-production-deployment)
- [9. Resetting / uninstalling](#9-resetting--uninstalling)
- [10. Troubleshooting](#10-troubleshooting)

---

## 1. Prerequisites

| Requirement | Notes |
|-------------|-------|
| **Python 3.10+** | Developed/tested on 3.14. Check with `python3 --version`. |
| **pip** | Ships with Python; the scripts upgrade it automatically. |
| **OS** | macOS / Linux (bash). Windows: use WSL or the manual steps in a compatible shell. |
| **Internet** | Only needed for `pip install`, and later for *real*-mode integrations. The app itself runs offline. |

No database server, Node.js, or external accounts are required. Front-end
assets (Tailwind, HTMX, Drawflow) load from CDNs at runtime.

---

## 2. Get the code

If you received this as a git repository:

```bash
git clone <your-repo-url> real-estate-agent
cd real-estate-agent
```

Or work directly in the existing project folder:

```bash
cd real-estate-agent
```

---

## 3. Quick start (one command)

```bash
./run.sh
```

`run.sh` creates a virtualenv (`.venv/`), installs dependencies, and starts the
server with auto-reload. Then open:

**http://127.0.0.1:8000**

That's it. The database is created and seeded on first start.

To change host/port:

```bash
APP_HOST=0.0.0.0 APP_PORT=8080 ./run.sh
```

---

## 4. Manual install

If you prefer explicit steps (or `run.sh` isn't available on your platform):

```bash
# 1. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install --upgrade pip
pip install -r requirements.txt

# 3. Start the server (auto-reload for development)
uvicorn app.main:app --reload

# ...or without auto-reload
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Dependencies (`requirements.txt`)
`fastapi`, `uvicorn[standard]`, `jinja2`, `python-multipart`, `httpx`,
`itsdangerous`, `cryptography`, `openpyxl`. Deliberately minimal.

---

## 5. First run & demo data

On first start the app auto-creates `data/realestate.db` and seeds:
- ~4 sample listings, ~3 leads, and an open house
- default comms/document templates
- a starter scheduled workflow

No keys are needed. With no keys:
- **AI** features use deterministic template fallbacks.
- **Communications** run in *mock* mode — simulated and fully logged with
  transcripts (nothing is actually sent).

The background scheduler ticks every 60 seconds while the app runs, so
scheduled workflows and inbound-email polling only happen with the app up.

---

## 6. Configuration (going live)

You flip channels from *mock* to *real* in the **Configuration** page — no code
changes. Two ways to provide credentials:

1. **In-app (recommended for real credentials)** — open **/config**, enter
   credentials, and switch each channel `mock → real`. Values are stored
   **encrypted** (Fernet) in the database and override environment variables.
2. **Environment / `.env`** — good for `APP_SECRET`, `APP_ENCRYPTION_KEY`, and
   local dev. Copy the example and edit:

   ```bash
   cp .env.example .env
   ```

Channel credential summary:

| Channel | Needed to go "real" |
|---------|--------------------|
| Email | `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` (STARTTLS) |
| WhatsApp | Twilio `ACCOUNT_SID`, `AUTH_TOKEN`, `WHATSAPP_FROM` |
| Voice | Twilio `ACCOUNT_SID`, `AUTH_TOKEN`, `VOICE_FROM` |
| Documents | `GOOGLE_SERVICE_ACCOUNT_JSON` (path to service-account JSON) |
| Listings | `MLS_API_KEY`, `ZILLOW_API_KEY`, `REALTOR_API_KEY` |
| AI (Claude) | `ANTHROPIC_API_KEY` (+ optional `ANTHROPIC_MODEL`) |

> ⚠️ **Never commit real credentials.** `.env`, `data/`, `*.db`, and `.enc_key`
> are already git-ignored. Do not paste live keys into source files — enter them
> in the Config page (encrypted) or a `.env` you keep local.

---

## 7. Generating keys & secrets

For production, set these two explicitly rather than relying on defaults.

**`APP_ENCRYPTION_KEY`** — a Fernet key for at-rest encryption:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

**`APP_SECRET`** — session cookie signing key (any strong random string):

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put both in `.env` (or your secrets manager):

```dotenv
APP_SECRET=<paste generated value>
APP_ENCRYPTION_KEY=<paste generated Fernet key>
```

Notes:
- If `APP_ENCRYPTION_KEY` is **not** set, the app generates one into
  `data/.enc_key` (perms `0600`). That's fine for local dev but **not** for
  multi-host prod — supply the key from a secrets manager instead.
- **Rotating `APP_ENCRYPTION_KEY` invalidates previously encrypted rows** — you
  must re-encrypt existing data. Decide on the key before storing real data.

---

## 8. Production deployment

1. **Set secrets** — `APP_SECRET` and `APP_ENCRYPTION_KEY` from a secrets
   manager (see §7).
2. **Terminate TLS** — run behind nginx / Caddy / an ingress. Then set the
   session cookie `https_only=True` in `app/main.py` (currently `False` for
   local HTTP).
3. **Add authentication** in front of the admin app. The public open-house
   sign-in page (`/oh/<token>`) is intentionally unauthenticated; everything
   else should be protected.
4. **Run without auto-reload**, binding to all interfaces behind the proxy:

   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   # or with more workers via gunicorn:
   # gunicorn app.main:app -k uvicorn.workers.UvicornWorker -w 2 -b 0.0.0.0:8000
   ```

   > The in-process 60s scheduler runs per worker. If you scale to multiple
   > workers/replicas, run the scheduler in a single dedicated process to avoid
   > duplicate workflow runs.
5. **Rate-limit** the public open-house endpoint at the proxy.
6. **Scale storage** — for multi-user/prod, migrate SQLite → Postgres. All SQL
   is isolated in `app/database.py`.

### Minimal Dockerfile (reference)

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV APP_HOST=0.0.0.0 APP_PORT=8000
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

Provide `APP_SECRET` and `APP_ENCRYPTION_KEY` as container secrets, and mount a
persistent volume for `data/` (or point `DATABASE_PATH` at managed storage).

---

## 9. Resetting / uninstalling

- **Reset all data / demo:** stop the app and delete the database — it re-seeds
  on next start:

  ```bash
  rm data/realestate.db
  ```

- **Full clean:** remove the virtualenv and runtime data:

  ```bash
  rm -rf .venv data/
  ```

  > Deleting `data/.enc_key` (inside `data/`) makes previously encrypted
  > interaction bodies and stored credentials unreadable. Only do this on a
  > fresh/disposable dataset.

---

## 10. Troubleshooting

| Symptom | Likely cause / fix |
|---------|--------------------|
| `command not found: python3` | Install Python 3.10+; on macOS `brew install python`. |
| `./run.sh: permission denied` | `chmod +x run.sh` then re-run. |
| Port already in use | Set a free port: `APP_PORT=8080 ./run.sh`, or stop the process using 8000. |
| Config page warns encryption is inactive | `cryptography` failed to import — reinstall deps: `pip install -r requirements.txt`. |
| AI replies look "templated" | No `ANTHROPIC_API_KEY` set — expected fallback. Add the key in **/config** or `.env`. |
| Real email/WhatsApp not sending | Channel still in `mock`, or missing/incorrect credentials — check **/config**. |
| Values show `[encrypted — cannot decrypt]` | `APP_ENCRYPTION_KEY` / `data/.enc_key` changed after data was written. Restore the original key or reset data. |
| Scheduled workflow didn't run | The app must be running (scheduler is in-process, 60s tick). |

---

For architecture, data model, and the full route map, see
[`DOCUMENTATION.md`](DOCUMENTATION.md).
