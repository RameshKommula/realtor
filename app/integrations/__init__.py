"""Pluggable integration providers (email, whatsapp, voice, docs, portals).

Every provider supports two modes:
  * mock  — default; no external calls, returns realistic simulated results.
  * real  — uses configured credentials (SMTP / Twilio / Google / portal APIs).

Mode + on/off is read from the settings table so the agent controls it from
the Configuration page with zero code changes.
"""
