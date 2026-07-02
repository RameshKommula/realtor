# EstateAI — Real Estate Agent Assistant

An end-to-end web assistant (agent/bot) that runs a real estate agent's day:
plans the day, lists properties, reaches out to buyers & sellers, follows up,
captures open-house leads, builds documents, and automates communications over
**email, WhatsApp, and voice** — each independently switchable on/off.

It runs **fully locally with zero external accounts** (everything works in
*mock mode*), and flips to live integrations from the Configuration page when
you're ready for production.

---

## Quick start (local MVP)

```bash
./run.sh
```

Then open **http://127.0.0.1:8000**. That's it — the script creates a venv,
installs dependencies, seeds demo data, and starts the server.

Manual alternative:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

No API keys are required. With no keys, the AI features use smart deterministic
templates; communications are simulated and fully logged with transcripts.

📚 **Docs:** [Technical documentation](docs/DOCUMENTATION.md) ·
[Installation & setup guide](docs/INSTALLATION.md) · [Security posture](SECURITY.md)

---

## What it does

| Area | Capability |
|------|-----------|
| **Dashboard** | AI-planned day (timeline), KPIs, hot leads, today's tasks, recent activity |
| **Assistant** | Ask anything or **assign work in plain language** — it answers or creates tasks/actions |
| **Tasks** | Kanban work board (To do / Doing / Done); agent can assign any work |
| **Listings** | CRUD properties, syndicate to MLS/Zillow/realtor.com, monitor views/leads |
| **Customers/Leads** | Preferences + **AI interest-matching** to listings, one-click send matches |
| **Sellers** | Track sellers, listings, and send updates |
| **Interactions** | Every email/WhatsApp/voice transcript, with **AI summaries** for long ones |
| **Open Houses** | Auto-generated **public sign-in page** (share link/QR). On signup the AI instantly captures the contact and sends property details + matches |
| **Documents** | Generate listing/sale **proposals** from templates; document repository |
| **Templates** | Editable library for all comms + documents with `{{placeholders}}` |
| **Workflows** | **Drag-and-drop builder** (triggers → actions) with schedules |
| **Automation** | Run follow-ups, syndication, listing monitoring |
| **Configuration** | Per-channel on/off + mock/real, encrypted credential storage |

### Inbound message triage
Incoming email/WhatsApp messages are read and **classified for real-estate
relevance** — only relevant messages get an auto-reply; everything else is
logged and ignored. (Try it: Interactions → *Simulate inbound*.)

### Security
- **All communication content (bodies/transcripts/summaries) is encrypted at
  rest** (Fernet / AES) — see `SECURITY.md`.
- Stored credentials are encrypted; real-mode transports use TLS (SMTP STARTTLS,
  HTTPS to Twilio/Claude). Security headers + signed sessions are enabled.

---

## Architecture

Single Python process — easy to run locally, easy to deploy.

```
FastAPI (routers)  →  Services (automation, workflows, templates, matching)
       │                     │
   Jinja2 + HTMX +      Integration providers (email / whatsapp / voice /
   Tailwind + Drawflow   docs / MLS|Zillow|realtor)  ── mock | real
       │                     │
   sqlite3 (stdlib, no ORM)  AI assistant (Claude when key set, else templates)
```

- `app/integrations/` — provider layer; each channel is **mock or real**, chosen
  from the Config page (stored in the `settings` table — no code change needed).
- `app/services/automation.py` — outreach, follow-ups, open-house capture,
  inbound triage, listing monitoring.
- `app/services/workflow_engine.py` — interprets the Drawflow graph + scheduler.
- `app/ai/assistant.py` — day plan, drafting, summarizing, matching, intent.
- `app/security.py` — at-rest encryption.

---

## Going to production (minimal config)

1. Copy `.env.example` → `.env`; set `APP_SECRET` and `APP_ENCRYPTION_KEY`
   (`python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"`).
2. In the **Configuration** page, enter credentials (encrypted) and switch the
   channels you want from `mock` → `real`:
   - Email: SMTP host/user/password
   - WhatsApp / Voice: Twilio SID/token/from-numbers
   - Listings: MLS/Zillow/realtor.com API keys
   - AI: `ANTHROPIC_API_KEY` to enable Claude drafting/summaries
3. Run behind TLS (e.g. `uvicorn`/`gunicorn` + nginx, or a container). Set
   `https_only=True` for the session cookie (see `app/main.py`).
4. For multi-user/prod scale, swap SQLite for Postgres (the data layer is small
   and isolated in `app/database.py`).

Run without auto-reload:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

---

## Notes
- Demo data is seeded on first run (4 listings, 3 leads, an open house, default
  templates, and a starter scheduled workflow). Delete `data/realestate.db` to reset.
- Scheduled workflows run while the app is running (in-process scheduler, 60s tick).
# realtor
