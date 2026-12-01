"""File durable de rappels ; aucun envoi réseau dans l'ordonnanceur.

Le commerçant reçoit son rappel sans dépendre du client : un bouton « Rappeler le client »
ouvre sa discussion avec le client, le rappel déjà écrit. Le bot n’écrit au client lui-même
qu’après son consentement (ACCEPTER WT-référence).
"""

import hashlib
import hmac
import json
import re
import time

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .client_copy import client_reminder, money, reminder_link, short_date
from .domain import schedule_status, text

WINDOW = 23 * 3600
MAX_LATENESS = 24 * 3600

_JOIN = """
SELECT r.*, e.status AS event_status, e.customer_phone, e.owner_sender,
       a.reference, a.client_name, a.product, a.total, a.paid, a.due_date, a.client_phone, a.data AS agreement_data,
       c.reminders_enabled, v.last_inbound_at,
       COALESCE(k.granted,0) AS consent, k.source_message_id AS consent_source
FROM reminders r
JOIN calendar_events e ON e.id=r.event_id
JOIN agreements a ON a.id=e.agreement_id
LEFT JOIN contacts c ON c.id=r.recipient
LEFT JOIN conversations v ON v.id=r.recipient
LEFT JOIN customer_consents k ON k.agreement_id=a.id AND k.phone=a.client_phone
"""


def _reason(row, now):
    if now - row["scheduled_at"] >= MAX_LATENESS:
        return "missed"
    if row["scheduled_at"] > now:
        return "not_due"
    if row["event_status"] != "open" or row["total"] is None or row["paid"] is None:
        return "cancelled"
    if row["paid"] >= row["total"]:
        return "paid"
    amount, _ = target(row)
    if amount is not None and amount <= 0:
        return "paid"
    if row["reminders_enabled"] != 1:
        return "stopped"
    if row["role"] not in {"merchant", "customer"}:
        return "cancelled"
    if row["role"] == "merchant":
        # Rappel privé du commerçant : le consentement du client ne le concerne pas.
        return None if row["recipient"] == row["owner_sender"] else "cancelled"
    if (not row["client_phone"] or row["client_phone"] != row["customer_phone"]
            or row["consent"] != 1 or not row["consent_source"]):
        return "pending_consent"
    if row["recipient"] != row["client_phone"]:
        return "cancelled"
    return None



def _pending_optout(store, row):
    """Un retrait reçu prend effet avant les messages coûteux encore en traitement.

    Le retrait du client arrête les messages que le bot lui adresse, pas le rappel du commerçant.
    """
    senders = (row["recipient"],) if row["role"] == "merchant" else (row["recipient"], row["client_phone"])
    records = store.db.execute(
        "SELECT sender,message FROM inbox WHERE sender = ANY(%s) "
        "AND status IN ('pending','processing')",
        (list(senders),),
    ).fetchall()
    for record in records:
        message = json.loads(record["message"])
        if message.get("type") != "text":
            continue
        body = message.get("text", {}).get("body", "")
        if not isinstance(body, str):
            continue
        command = body.strip().casefold()
        if command == "stop":
            return True
        refusal = re.fullmatch(r"refuser\s+(?:wt-)?([a-f0-9]{8})", command)
        if (record["sender"] == row["client_phone"] and refusal
                and "WT-" + refusal[1].upper() == row["reference"]):
            return True
    return False


def _within_window(row, now):
    stamp = row["last_inbound_at"]
    return stamp is not None and 0 <= now - stamp < WINDOW


def target(row, paid=None):
    """Montant et date rappelés : l’échéance visée par ce rappel, sinon le solde et la date unique."""
    paid = row["paid"] if paid is None else paid
    balance = row["total"] - paid if row["total"] is not None and paid is not None else None
    try:
        data = json.loads(row.get("agreement_data") or "{}")
    except (TypeError, ValueError):
        data = {}
    if data.get("installments") and row.get("scheduled_at"):
        sent = datetime.fromtimestamp(row["scheduled_at"], ZoneInfo("Africa/Ouagadougou")).date()
        items = schedule_status({**data, "total": row["total"]}, paid, date.min)
        matched = False
        for due in (sent, sent + timedelta(days=1)):
            scheduled = [item for item in items if item["due_date"] == due]
            if scheduled:
                matched = True
                amount = sum(item["remaining"] for item in scheduled)
                if amount:
                    return amount, due.isoformat()
        if matched:
            return 0, sent.isoformat()
    return balance, row["due_date"]


def customer_text(row, amount, due):
    return text(
        f"Rappel pour l’accord {row['reference']} : {amount} F CFA à payer, échéance {due}. "
        "Envoyez STOP pour arrêter les rappels."
    )


def merchant_message(row, amount, due):
    """Rappel au commerçant ; avec le numéro du client, un bouton ouvre leur discussion."""
    client = (row.get("client_name") or "").strip() or "Ton client"
    body = f"⏰ Rappel : {client} doit te payer {money(amount)} le {short_date(due)}"
    if row.get("product"):
        body += f" ({row['product']})"
    body += f".\nAccord {row['reference']}."
    link = reminder_link(row.get("client_phone"), client_reminder(row, amount, due))
    if not link:
        return text(body + "\n\nEnvoie STOP pour arrêter les rappels.")
    body += ("\n\nLe bouton ouvre ta discussion avec le client, le rappel déjà écrit : "
             "il te reste à appuyer sur Envoyer.\nEnvoie STOP pour arrêter les rappels.")
    return {
        "type": "interactive",
        "interactive": {
            "type": "cta_url",
            "body": {"text": body[:1024]},
            "action": {"name": "cta_url",
                       "parameters": {"display_text": "Rappeler le client", "url": link}},
        },
    }


def link_token(reminder_id, secret):
    """Jeton du bouton du modèle Meta : l’identifiant signé, sans donnée du client."""
    signature = hmac.new(secret.encode(), f"rappel:{reminder_id}".encode(), hashlib.sha256).hexdigest()
    return f"{reminder_id}-{signature[:24]}"


def _template(name, settings, values, button=None):
    components = [{"type": "body", "parameters": [{"type": "text", "text": str(v)} for v in values]}]
    if button:
        components.append({"type": "button", "sub_type": "url", "index": "0",
                           "parameters": [{"type": "text", "text": button}]})
    return {"type": "template", "template": {
        "name": name, "language": {"code": settings.reminder_template_language},
        "components": components}}


def _payload(row, settings, now):
    amount, due = target(row)
    if row.get("role") == "merchant":
        if _within_window(row, now):
            return merchant_message(row, amount, due)
        secret = settings.meta_app_secret.get_secret_value() if getattr(settings, "meta_app_secret", None) else ""
        name = getattr(settings, "merchant_reminder_template_name", "")
        if not name or not secret:
            return None
        # Montant en 2e position, comme le modèle client : la mise à jour après paiement est commune.
        client = (row.get("client_name") or "").strip() or "Ton client"
        return _template(name, settings, (client, amount, short_date(due), row["reference"]),
                         link_token(row["id"], secret))
    if _within_window(row, now):
        return customer_text(row, amount, due)
    if not settings.reminder_template_name:
        return None
    return _template(settings.reminder_template_name, settings, (row["reference"], amount, due))


def refresh_payload(store, reminder_id, payload):
    """Après un paiement, remet à jour un rappel en file (même transaction que le solde)."""
    row = store.db.execute(_JOIN + " WHERE r.id=%s", (reminder_id,)).fetchone()
    if row is None:
        return payload
    amount, due = target(row)
    if payload.get("type") == "template":
        payload["template"]["components"][0]["parameters"][1]["text"] = str(amount)
        return payload
    return merchant_message(row, amount, due) if row["role"] == "merchant" else customer_text(row, amount, due)


def client_link(store, settings, token):
    """Lien wa.me du bouton du modèle, recalculé au clic ; None si jeton invalide ou rien à payer."""
    secret = settings.meta_app_secret.get_secret_value()
    identifier, _, _ = token.partition("-")
    if not secret or not identifier.isdigit() or not hmac.compare_digest(token, link_token(int(identifier), secret)):
        return None
    with store.lock:
        row = store.db.execute(_JOIN + " WHERE r.id=%s AND r.role='merchant'", (int(identifier),)).fetchone()
    if row is None or row["event_status"] != "open" or row["total"] is None or row["paid"] is None:
        return None
    amount, due = target(row)
    if amount is None or amount <= 0:
        return None
    return reminder_link(row["client_phone"], client_reminder(row, amount, due))


def queue_due_reminders(store, settings, now=None):
    """Réévalue consentement/template, puis inscrit rappel+sortie dans un seul commit."""
    if not settings.reminder_enabled:
        return 0
    now = time.time() if now is None else now
    queued = 0
    with store.lock, store.db:
        # Le verrou consultatif protège également contre deux connexions/processus concurrents.
        store.db.execute("SELECT pg_advisory_xact_lock(hashtext('wuumtaaba:queue'))")
        rows = store.db.execute(
            _JOIN + " WHERE r.status IN ('pending','pending_consent','blocked_template') "
            "AND r.outbox_id IS NULL AND r.scheduled_at<=%s ORDER BY r.scheduled_at,r.id",
            (now,),
        ).fetchall()
        for row in rows:
            if _pending_optout(store, row):
                continue
            reason = _reason(row, now)
            payload = None if reason else _payload(row, settings, now)
            if reason or payload is None:
                status = reason or "blocked_template"
                store.db.execute("UPDATE reminders SET status=%s WHERE id=%s", (status, row["id"]))
                if status != row["status"]:
                    store._audit("reminder_status", row["id"], {"status": status})
                continue
            outbox_id = store.queue_outbox(row["recipient"], payload, created_at=now)
            store.db.execute(
                "UPDATE outbox SET category='reminder',reminder_id=%s WHERE id=%s",
                (row["id"], outbox_id),
            )
            store.db.execute(
                "UPDATE reminders SET status='queued',payload=%s,outbox_id=%s WHERE id=%s",
                (json.dumps(payload), outbox_id, row["id"]),
            )
            store._audit("reminder_queued", row["id"], {"outbox_id": outbox_id})
            queued += 1
    return queued


def can_send_outbox(store, outgoing, now=None):
    """Dernier contrôle juste avant l'envoi (STOP/révocation/paiement/fenêtre Meta)."""
    if outgoing.get("category") != "reminder":
        return True
    now = time.time() if now is None else now
    with store.lock, store.db:
        row = store.db.execute(_JOIN + " WHERE r.id=%s", (outgoing.get("reminder_id"),)).fetchone()
        if row is None or row["outbox_id"] != outgoing["id"] or row["status"] != "queued":
            return False
        reason = "cancelled_consent" if _pending_optout(store, row) else _reason(row, now)
        if (not reason and outgoing["content"].get("type") in {"text", "interactive"}
                and not _within_window(row, now)):
            reason = "missed_window"
        if reason:
            # Une sortie déjà créée ne peut jamais être réinsérée après révocation.
            status = "cancelled_consent" if reason == "pending_consent" else reason
            store.db.execute("UPDATE reminders SET status=%s WHERE id=%s", (status, row["id"]))
            store._audit("reminder_status", row["id"], {"status": status})
            return False
        return True
