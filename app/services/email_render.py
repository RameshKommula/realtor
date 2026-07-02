"""Render warm, attractive HTML emails (header, hero photo, gallery, CTA)
from a plain-text body. Email-client-safe inline CSS, 600px table layout."""
from __future__ import annotations

import html as _html


def _paras(body_text: str) -> str:
    blocks = [b.strip() for b in (body_text or "").split("\n") if b.strip()]
    out = []
    for b in blocks:
        out.append(
            f'<p style="margin:0 0 14px;line-height:1.65;color:#334155;font-size:15px">'
            f'{_html.escape(b)}</p>')
    return "".join(out)


def render_html(body_text: str, *, agency: str, agent: str, hero: str | None = None,
                images: list[str] | None = None, cta_url: str | None = None,
                cta_label: str = "View listing & photos") -> str:
    hero_html = (f'<tr><td><img src="{hero}" alt="" '
                 f'style="width:100%;max-height:300px;object-fit:cover;display:block"></td></tr>'
                 if hero else "")
    gallery = ""
    imgs = [u for u in (images or []) if u and u != hero][:3]
    if imgs:
        cells = "".join(
            f'<td style="padding:3px"><img src="{u}" alt="" '
            f'style="width:100%;height:96px;object-fit:cover;border-radius:10px;display:block"></td>'
            for u in imgs)
        gallery = (f'<table width="100%" cellpadding="0" cellspacing="0" '
                   f'style="margin:6px 0 4px"><tr>{cells}</tr></table>')
    cta = ""
    if cta_url:
        cta = (f'<div style="margin:20px 0 4px"><a href="{cta_url}" '
               f'style="display:inline-block;background:linear-gradient(135deg,#4f46e5,#7c3aed);'
               f'color:#fff;text-decoration:none;padding:13px 26px;border-radius:12px;'
               f'font-weight:600;font-size:14px">{_html.escape(cta_label)} →</a></div>')
    agency_e, agent_e = _html.escape(agency), _html.escape(agent)
    return f"""<!doctype html><html><body style="margin:0;background:#eef1f7;font-family:'Helvetica Neue',Arial,sans-serif">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#eef1f7;padding:28px 0"><tr><td align="center">
<table width="600" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:18px;overflow:hidden;box-shadow:0 14px 40px -16px rgba(15,23,42,.28)">
<tr><td style="background:linear-gradient(135deg,#4f46e5,#7c3aed);padding:20px 26px">
  <span style="color:#fff;font-weight:800;font-size:19px;letter-spacing:-.2px">🏡 {agency_e}</span></td></tr>
{hero_html}
<tr><td style="padding:26px">
{_paras(body_text)}
{gallery}
{cta}
</td></tr>
<tr><td style="padding:18px 26px;background:#f8fafc;border-top:1px solid #eef0f6">
  <div style="color:#475569;font-size:13px;font-weight:600">{agent_e}</div>
  <div style="color:#94a3b8;font-size:12px;margin-top:2px">{agency_e}</div>
</td></tr>
</table>
<div style="color:#9aa3b2;font-size:11px;margin-top:14px">You're receiving this because you connected with {agency_e}.</div>
</td></tr></table></body></html>"""
