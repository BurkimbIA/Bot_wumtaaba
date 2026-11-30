"""Owner-scoped read API. Pairing is proven by an inbound WhatsApp message."""

import hashlib
import re
import secrets
import time
from collections import deque

from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Request, Response

from .domain import display_name, schedule_status

# Ordre alphabétique du nom de famille, comme « Mes accords » dans WhatsApp.
FAMILY_ORDER = ("lower(COALESCE(NULLIF(a.data::jsonb->>'client_family_name',''),"
                "NULLIF(a.client_name,''),'\uffff'))")
CLIENT_KEY = "CASE WHEN COALESCE(a.client_phone,'')<>'' THEN 'phone:'||a.client_phone ELSE 'agreement:'||a.id END"
BALANCE = ("CASE WHEN a.total IS NOT NULL AND a.paid IS NOT NULL THEN GREATEST(a.total-a.paid,0) "
           "ELSE NULLIF(a.data::jsonb->>'remaining','')::bigint END")
INCOMPLETE = "a.client_name IS NULL OR a.product IS NULL OR a.total IS NULL OR a.paid IS NULL OR a.due_date IS NULL"


def is_late(data, paid, total, due_date, today):
    """En retard si une échéance passée n’est pas couverte ; sans plan, la date unique."""
    if total is None or paid is None or paid >= total:
        return False
    schedule = schedule_status({**data, "total": total}, paid, today)
    if schedule:
        return any(item["status"] == "late" for item in schedule)
    return bool(due_date) and due_date < today.isoformat()


def _json(value):
    import json

    try:
        return json.loads(value) if isinstance(value, str) else (value or {})
    except ValueError:
        return {}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def pairing_operation(sender):
    code = secrets.token_hex(6).upper()
    return {
        "_operation": "mobile_pair",
        "hash": digest(code),
        "sender": sender,
        "expires_at": time.time() + 300,
    }, code


def apply_mobile_operation(db, sender, operation):
    if operation["_operation"] == "mobile_pair":
        db.execute(
            "DELETE FROM mobile_codes WHERE sender=%s OR expires_at<=%s", (sender, time.time())
        )
        db.execute(
            "INSERT INTO mobile_codes VALUES(%s,%s,%s)",
            (operation["hash"], sender, operation["expires_at"]),
        )
    else:
        db.execute("DELETE FROM mobile_codes WHERE sender=%s", (sender,))
        db.execute("DELETE FROM mobile_tokens WHERE sender=%s", (sender,))


def install_mobile(app):
    router = APIRouter(prefix="/mobile/v1")
    # Global bound prevents rotating source addresses from bypassing the code-exchange budget.
    attempts = deque(maxlen=60)

    def owner(request):
        value = request.headers.get("authorization", "")
        if not value.startswith("Bearer ") or len(value) > 200:
            raise HTTPException(401, "Reconnecte ton application depuis WhatsApp.")
        store = request.app.state.store
        with store.lock:
            row = store.db.execute(
                "SELECT sender FROM mobile_tokens WHERE hash=%s AND expires_at>%s",
                (digest(value[7:]), time.time()),
            ).fetchone()
        if not row:
            raise HTTPException(401, "Session expirée. Demande un nouveau code dans WhatsApp.")
        return row[0]

    @router.post("/session")
    async def exchange(request: Request):
        now = time.time()
        while attempts and attempts[0] < now - 300:
            attempts.popleft()
        if len(attempts) >= 30:
            raise HTTPException(429, "Trop de tentatives. Réessaie dans cinq minutes.")
        attempts.append(now)
        raw = bytearray()
        async for part in request.stream():
            raw.extend(part)
            if len(raw) > 256:
                raise HTTPException(413, "Requête trop volumineuse")
        import json

        try:
            body = json.loads(raw)
            code = body["code"].strip().upper()
            if not re.fullmatch("[A-F0-9]{12}", code):
                raise ValueError()
        except (ValueError, TypeError, KeyError, AttributeError):
            raise HTTPException(401, "Code invalide ou expiré.") from None
        store = request.app.state.store
        token = secrets.token_urlsafe(32)
        with store.lock, store.db:
            row = store.db.execute(
                "SELECT sender FROM mobile_codes WHERE hash=%s AND expires_at>%s FOR UPDATE", (digest(code), now)
            ).fetchone()
            if not row:
                raise HTTPException(401, "Code invalide ou expiré.")
            store.db.execute("DELETE FROM mobile_codes WHERE hash=%s", (digest(code),))
            store.db.execute("DELETE FROM mobile_tokens WHERE expires_at<=%s", (now,))
            # Keep at most five devices per merchant.
            old = store.db.execute(
                "SELECT hash FROM mobile_tokens WHERE sender=%s ORDER BY expires_at DESC OFFSET 4",
                (row[0],),
            ).fetchall()
            for expired in old:
                store.db.execute("DELETE FROM mobile_tokens WHERE hash=%s", (expired[0],))
            store.db.execute(
                "INSERT INTO mobile_tokens VALUES(%s,%s,%s)", (digest(token), row[0], now + 30 * 86400)
            )
        return {"token": token, "sender": row[0], "expires_at": now + 30 * 86400}

    @router.delete("/session", status_code=204)
    async def logout(request: Request):
        owner(request)
        store = request.app.state.store
        with store.lock, store.db:
            store.db.execute(
                "DELETE FROM mobile_tokens WHERE hash=%s",
                (digest(request.headers["authorization"][7:]),),
            )
        return Response(status_code=204)

    @router.get("/summary")
    async def summary(request: Request):
        sender = owner(request)
        store = request.app.state.store
        with store.lock:
            row = store.db.execute(
                f"SELECT COUNT(*) AS agreements,COUNT(DISTINCT {CLIENT_KEY}) AS clients,"
                "COALESCE(SUM(total),0) AS total,COALESCE(SUM(paid),0) AS paid,"
                f"COALESCE(SUM({BALANCE}),0) AS balance,"
                f"COUNT(*) FILTER (WHERE {INCOMPLETE}) AS incomplete,"
                "0 AS overdue "
                "FROM agreements a WHERE sender=%s",
                (sender,),
            ).fetchone()
            open_rows = store.db.execute(
                "SELECT data,total,paid,due_date FROM agreements WHERE sender=%s AND total>paid", (sender,)
            ).fetchall()
        today = datetime.now(ZoneInfo("Africa/Ouagadougou")).date()
        overdue = sum(is_late(_json(r["data"]), r["paid"], r["total"], r["due_date"], today) for r in open_rows)
        return {**dict(row), "overdue": overdue, "sender": sender, "updated_at": time.time()}

    @router.get("/clients")
    async def clients(
        request: Request, q: str = Query("", max_length=100), page: int = Query(1, ge=1)
    ):
        sender = owner(request)
        store = request.app.state.store
        with store.lock:
            rows = store.db.execute(
                f"SELECT {CLIENT_KEY} AS id,COALESCE(MAX(a.client_name),'Client non renseigné') AS name,"
                "MAX(a.client_phone) AS phone,COUNT(*) AS agreements,SUM(a.total) AS total,"
                f"SUM(a.paid) AS paid,SUM({BALANCE}) AS balance,"
                f"COUNT(*) FILTER (WHERE {INCOMPLETE}) AS incomplete "
                "FROM agreements a WHERE sender=%s GROUP BY 1 "
                "HAVING MAX(CASE WHEN strpos(search_fold(COALESCE(client_name,'')),search_fold(%s))>0 "
                "OR strpos(COALESCE(client_phone,''),%s)>0 THEN 1 ELSE 0 END)=1 "
                "ORDER BY balance DESC,id LIMIT 26 OFFSET %s",
                (sender, q, q, (page - 1) * 25),
            ).fetchall()
        return {"items": [dict(row) for row in rows[:25]], "has_more": len(rows) > 25, "page": page}

    @router.get("/agreements")
    async def agreements(
        request: Request,
        q: str = Query("", max_length=100),
        status: str = Query("all", pattern="^(all|open|settled|overdue)$"),
        client: str = Query("", max_length=150),
        page: int = Query(1, ge=1),
    ):
        sender = owner(request)
        store = request.app.state.store
        with store.lock:
            rows = store.db.execute(
                f"SELECT a.id,a.reference,COALESCE(a.client_name,'Client non renseigné') AS client,a.client_phone,"
                f"COALESCE(a.product,'Produit non renseigné') AS product,a.total,a.paid,{BALANCE} AS balance,a.due_date,a.created_at,"
                f"{CLIENT_KEY} AS client_id,a.data::jsonb->>'client_family_name' AS client_family_name,a.data "
                "FROM agreements a WHERE a.sender=%s "
                "AND (strpos(search_fold(COALESCE(a.client_name,'')||' '||COALESCE(a.product,'')||' '||COALESCE(a.reference,'')),search_fold(%s))>0) "
                f"AND (%s='' OR {CLIENT_KEY}=%s) "
                "AND (%s='all' OR (%s='open' AND a.total>a.paid) OR (%s='settled' AND a.total=a.paid) "
                # Large en SQL (une échéance passée existe), précisé ensuite par is_late.
                "OR (%s='overdue' AND a.total>a.paid AND (a.due_date<CURRENT_DATE::text OR EXISTS("
                "SELECT 1 FROM jsonb_array_elements(COALESCE(a.data::jsonb->'installments','[]'::jsonb)) i "
                "WHERE i->>'due_date'<CURRENT_DATE::text)))) "
                f"ORDER BY {FAMILY_ORDER},a.created_at DESC,a.id LIMIT 26 OFFSET %s",
                (sender, q, client, client, status, status, status, status, (page - 1) * 25),
            ).fetchall()
        today = datetime.now(ZoneInfo("Africa/Ouagadougou")).date()
        items = []
        for row in rows[:25]:
            item = dict(row)
            data = _json(item.pop("data"))
            item["client_display"] = display_name(row["client"], row["client_family_name"])
            item["late"] = is_late(data, row["paid"], row["total"], row["due_date"], today)
            if status != "overdue" or item["late"]:
                items.append(item)
        return {"items": items, "has_more": len(rows) > 25, "page": page}

    @router.get("/agreements/{identifier}")
    async def agreement(request: Request, identifier: str, page: int = Query(1, ge=1)):
        sender = owner(request)
        store = request.app.state.store
        with store.lock:
            row = store.get_agreement(sender, identifier)
            if not row:
                raise HTTPException(404, "Accord introuvable")
            history = store.payment_history(sender, identifier, offset=(page - 1) * 25, limit=26)
        today = datetime.now(ZoneInfo("Africa/Ouagadougou")).date()
        # Échéancier avec statut calculé côté serveur : paid, late ou due, comme dans WhatsApp.
        schedule = [
            {**item, "due_date": item["due_date"].isoformat() if item["due_date"] else None}
            for item in schedule_status(row, row.get("paid"), today)
        ]
        return {**row, "client": row.get("client") or "Client non renseigné",
                "client_display": display_name(row.get("client"), row.get("client_family_name")),
                "schedule": schedule,
                "late": is_late(row, row.get("paid"), row.get("total"), row.get("due_date"), today),
                "product": row.get("product") or "Produit non renseigné",
                "payments": history[:25], "has_more": len(history) > 25, "page": page}

    @app.middleware("http")
    async def mobile_privacy(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/mobile/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
        return response

    app.include_router(router)
