"""Launch the read-only Mes accords Flow with the recipient's own agreement snapshot."""

from uuid import uuid4

from .domain import display_name
from .payments import money


def agreement_item(row):
    client = display_name(row.get("client"), row.get("client_family_name"))
    product = row.get("product") or "Produit non renseigné"
    total, paid = row.get("total"), row.get("paid")
    balance = money(total - paid if total is not None and paid is not None else None)
    details = {
        "client": client,
        "product": product,
        "reference": "WT-" + row["id"][:8].upper(),
        "total": money(total),
        "paid": money(paid),
        "balance": balance,
        "due_date": str(row.get("due_date") or "Non renseignée"),
    }
    return {
        "id": row["id"],
        "main-content": {"title": client[:30], "description": product[:20], "metadata": f"Reste • {balance}"},
        "on-click-action": {
            "name": "navigate",
            "next": {"type": "screen", "name": "DETAIL"},
            "payload": details,
        },
    }


def flow_replies(store, sender, replies, settings):
    for reply in replies:
        interactive = reply.get("interactive", {})
        buttons = interactive.get("action", {}).get("buttons", [])
        if not any(button.get("reply", {}).get("id") == "list:0" for button in buttons):
            yield reply
            continue
        # Keep the classic menu available even before the merchant has an agreement.
        page = 20
        rows = store.list_agreements(sender, limit=page + 1)
        if not rows:
            yield reply
            continue
        remaining = [button for button in buttons if button.get("reply", {}).get("id") != "list:0"]
        if remaining:
            yield {**reply, "interactive": {**interactive, "action": {"buttons": remaining}}}
        description = "Consulte tes accords enregistrés."
        if len(rows) > page:
            description = f"Tes {page} premiers accords. Écris « Mes accords » pour parcourir tout le carnet."
        yield {
            "type": "interactive",
            "interactive": {
                "type": "flow",
                "body": {"text": description},
                "action": {
                    "name": "flow",
                    "parameters": {
                        "flow_message_version": "3",
                        "flow_id": settings.whatsapp_agreements_flow_id,
                        "mode": settings.whatsapp_agreements_flow_mode,
                        "flow_token": "agreements:" + uuid4().hex,
                        "flow_cta": "Mes accords",
                        "flow_action": "navigate",
                        "flow_action_payload": {
                            "screen": "AGREEMENTS",
                            "data": {"agreements": [agreement_item(row) for row in rows[:page]]},
                        },
                    },
                },
            },
        }
