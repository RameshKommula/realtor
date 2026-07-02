from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import database as db, security
from ..services import connections_service as svc
from ..web import templates

router = APIRouter(prefix="/connections")


@router.get("")
def list_connections(request: Request):
    rows = db.query("SELECT * FROM connections ORDER BY id DESC")
    return templates.page("connections.html", request, connections=rows,
                          auth_types=svc.AUTH_TYPES)


@router.post("")
def create_connection(
    name: str = Form(...), base_url: str = Form(...), description: str = Form(""),
    auth_type: str = Form("none"), auth_key_name: str = Form(""),
    auth_secret: str = Form(""), test_path: str = Form(""),
    http_method: str = Form("GET"), extra_headers: str = Form(""),
):
    db.insert("connections", {
        "name": name, "base_url": base_url.strip(), "description": description,
        "auth_type": auth_type, "auth_key_name": auth_key_name.strip(),
        "auth_secret": security.encrypt(auth_secret.strip()) if auth_secret.strip() else "",
        "test_path": test_path.strip(), "http_method": http_method,
        "extra_headers": extra_headers.strip(), "enabled": 1,
    })
    return RedirectResponse("/connections", status_code=303)


@router.post("/{cid}/edit")
def edit_connection(
    cid: int, name: str = Form(...), base_url: str = Form(...),
    description: str = Form(""), auth_type: str = Form("none"),
    auth_key_name: str = Form(""), auth_secret: str = Form(""),
    test_path: str = Form(""), http_method: str = Form("GET"),
    extra_headers: str = Form(""), enabled: str = Form(""),
):
    data = {
        "name": name, "base_url": base_url.strip(), "description": description,
        "auth_type": auth_type, "auth_key_name": auth_key_name.strip(),
        "test_path": test_path.strip(), "http_method": http_method,
        "extra_headers": extra_headers.strip(), "enabled": 1 if enabled else 0,
    }
    if auth_secret.strip():  # only overwrite secret when a new value is supplied
        data["auth_secret"] = security.encrypt(auth_secret.strip())
    db.update("connections", cid, data)
    return RedirectResponse("/connections", status_code=303)


@router.post("/{cid}/test")
def test_connection(cid: int):
    conn = db.get("connections", cid)
    if not conn:
        return JSONResponse({"ok": False, "message": "Connection not found."})
    ok, message = svc.test_connection(conn)
    svc.save_test_result(cid, ok)
    return JSONResponse({"ok": ok, "message": message})


@router.post("/{cid}/delete")
def delete_connection(cid: int):
    db.delete("connections", cid)
    return RedirectResponse("/connections", status_code=303)
