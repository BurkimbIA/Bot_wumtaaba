"""Deterministic payment dialogue; financial writes are returned to the inbox transaction."""

import re
from datetime import UTC, datetime
from uuid import uuid4

from zoneinfo import ZoneInfo

from .client_copy import send_to_client_button
from .domain import buttons, display_name, money_line, schedule_status, text


def money(amount):
    if amount is None:
        return "Non renseigné"
    return f"{amount:,}".replace(",", " ") + " F CFA"


def reference(value):
    match = re.fullmatch(r"(?:wt-)?([a-f0-9]{8})", value.strip(), re.IGNORECASE)
    return "WT-" + match[1].upper() if match else value.strip()


def detail(store, sender, ref, page=0, app_url=""):
    """Fiche d’un accord : montants, échéancier avec statuts, contact, lien vers l’app."""
    row = store.get_agreement(sender, reference(ref))
    if not row:
        return [text("Aucun accord correspondant dans ton carnet.")]
    today = datetime.now(ZoneInfo("Africa/Ouagadougou")).date()
    name = display_name(row.get("client"), row.get("client_family_name"))
    lines = [f"*{name}*" + (f" · {row['product']}" if row.get("product") else "")]
    if row.get("key_points"):
        lines.append("📝 " + row["key_points"])
    amounts = money_line(row["total"], row["paid"], row["balance"])
    if amounts:
        lines.append(amounts)
    schedule = schedule_status(row, row.get("paid"), today)
    if schedule:
        lines.append("\n📅 *Échéances*")
        icons = {"paid": "✅", "late": "⚠️", "due": "⏳"}
        for item in schedule:
            when = item["due_date"].strftime("%d/%m/%Y") if item["due_date"] else "date ?"
            parts = [when, short(item["amount"]) if item["amount"] is not None else None, item["label"]]
            line = icons[item["status"]] + " " + " · ".join(p for p in parts if p)
            if item["status"] != "paid" and item["covered"]:
                line += f" · {short(item['covered'])} déjà versés"
            lines.append(line)
    elif row.get("due_date"):
        lines.append(f"\n📅 Date prévue : {_date(row['due_date'])}")
    paid_lines = payment_lines(store, sender, row)
    if paid_lines:
        lines += ["\n💰 *Versements*"] + paid_lines
    footer = []
    if row.get("client_phone"):
        footer.append("📞 +" + row["client_phone"])
    footer.append(f"Réf. {row['reference']}")
    if app_url:
        footer.append("🔗 Plus de détails : " + app_url.replace("{reference}", row["reference"]))
    lines.append("\n" + "\n".join(footer))
    if page:
        return history(store, sender, row, page - 1)
    made_on = datetime.fromtimestamp(row["created_at"], ZoneInfo("Africa/Ouagadougou")).date()
    share = send_to_client_button(row, row["reference"], made_on)
    return [text("\n".join(lines))] + ([share] if share else []) + [
        buttons("Que souhaites-tu faire ?", [(f"update:{row['id']}", "✏️ Mettre à jour"), ("list:0", "Mes accords")]),
    ]


LABELS = {"initial": "Avance", "legacy_settlement": "Règlement historique déclaré", "settlement": "Règlement déclaré"}


def payment_lines(store, sender, row, keep=5):
    """Les derniers versements, du plus ancien au plus récent ; le plus ancien est résumé au-delà."""
    payments = store.payment_history(sender, row["id"], limit=200)
    lines = [
        datetime.fromtimestamp(p["created_at"], ZoneInfo("Africa/Ouagadougou")).strftime("%d/%m/%Y")
        + f" · {LABELS.get(p['kind'], 'Paiement')} : {short(p['amount'])}"
        for p in payments
    ]
    if len(lines) > keep:
        lines = [f"… {len(lines) - keep} versements plus anciens"] + lines[-keep:]
    return lines


def history(store, sender, row, page=0):
    payments = store.payment_history(sender, row["id"], offset=page * 5, limit=6)
    lines = [f"*Versements · {display_name(row.get('client'), row.get('client_family_name'))}*"]
    for payment in payments[:5]:
        stamp = datetime.fromtimestamp(payment["created_at"], UTC).strftime("%d/%m/%Y")
        label = LABELS.get(payment["kind"], "Paiement")
        lines.append(f"{stamp} · {label} : {money(payment['amount'])}")
    if not payments:
        lines.append("Aucun versement sur cette page.")
    lines.append("\nVersements déclarés par le commerçant, sans vérification bancaire.")
    choices = []
    if len(payments) > 5:
        choices.append((f"history:{row['id']}:{page + 2}", "Suite"))
    choices += [(f"detail:{row['id']}", "Retour à l’accord"), ("list:0", "Mes accords")]
    return [text("\n".join(lines)), buttons("Que souhaites-tu faire ?", choices)]


def short(amount):
    return f"{amount:,}".replace(",", " ") + " F" if amount is not None else "?"


def _date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return str(value)


def prepare(store, sender, state, body):
    """Accept only an explicit integer amount, never a guessed amount from an LLM."""
    if state.get("mode") == "payment_select":
        ref = reference(body)
        row = store.get_agreement(sender, ref)
        if not row:
            # Search is owner-scoped and limited; homonyms are never chosen automatically.
            with store.lock:
                rows = store.db.execute(
                    "SELECT id,reference,client_name,paid,total FROM agreements WHERE sender=%s "
                    "AND strpos(search_fold(client_name),search_fold(%s))>0 ORDER BY created_at DESC LIMIT 6",
                    (sender, body.strip()[:100]),
                ).fetchall()
            if not rows:
                return (
                    state,
                    [text("Accord introuvable. Envoie sa référence WT-… ou le nom du client.")],
                    None,
                )
            choices = [
                {
                    "id": "payment:" + r["id"],
                    "title": r["reference"],
                    "description": f"{(r['client_name'] or 'Client non renseigné')[:30]} · reste "
                    + money(r['total'] - r['paid'] if r['total'] is not None and r['paid'] is not None else None),
                }
                for r in rows
            ]
            return (
                state,
                [
                    {
                        "type": "interactive",
                        "interactive": {
                            "type": "list",
                            "body": {"text": "Choisis précisément l’accord à créditer."},
                            "action": {
                                "button": "Choisir l’accord",
                                "sections": [{"title": "Accords", "rows": choices}],
                            },
                        },
                    }
                ],
                None,
            )
        return start(row)
    row = store.get_agreement(sender, state.get("agreement_id", ""))
    if row is None:
        return {}, [text("Accord introuvable. Reprends depuis Mes accords.")], None
    if row["balance"] is None or row.get("total") is None or row.get("paid") is None:
        return {}, [text("Le prix total ou le montant déjà payé n’est pas renseigné. Aucun paiement ajouté.")], None
    clean = re.sub(r"[ \u00a0\u202f]", "", body.strip())
    clean = re.sub(r"(?i)(?:fcfa|francscfa|francs)?[.!]?$", "", clean)
    if not re.fullmatch(r"[0-9]{1,10}", clean):
        state.pop("payment", None)
        return (
            state,
            [
                text(
                    "Envoie uniquement un montant entier en F CFA, par exemple 20 000. Aucun paiement enregistré."
                )
            ],
            None,
        )
    amount = int(clean)
    if not 0 < amount <= row["balance"]:
        state.pop("payment", None)
        return (
            state,
            [text(f"Le montant doit être positif et ne pas dépasser {money(row['balance'])}.")],
            None,
        )
    operation = {
        "_operation": "payment",
        "id": uuid4().hex,
        "agreement_id": row["id"],
        "amount": amount,
        "expected_paid": row["paid"],
    }
    state["payment"] = operation
    state.pop("pending_audio", None)
    return (
        state,
        [
            buttons(
                f"*Paiement à vérifier · {row['reference']}*\n"
                f"{row.get('client') or 'Client non renseigné'} · {(row.get('product') or 'Produit non renseigné')[:120]}\n"
                f"Nouveau versement : {money(amount)}\nDéjà payé : {money(row['paid'])}\n"
                f"Payé après validation : {money(row['paid'] + amount)}\n"
                f"*Nouveau reste : {money(row['balance'] - amount)}*\n"
                "Corrige le montant par message ou confirme.",
                [("payconfirm:" + operation["id"], "Enregistrer"), ("paycancel", "Annuler")],
            )
        ],
        None,
    )


def start(row):
    if row["balance"] is None or row.get("total") is None or row.get("paid") is None:
        return {}, [text("Le prix total ou le montant déjà payé n’est pas renseigné. Aucun paiement ajouté.")], None
    if not row["balance"]:
        return {}, [text("Cet accord est déjà soldé. Aucun paiement ajouté.")], None
    return (
        {"mode": "payment_amount", "agreement_id": row["id"]},
        [
            text(
                f"*{row['reference']} · {row.get('client') or 'Client non renseigné'}*\nReste : {money(row['balance'])}\n"
                "Quel montant viens-tu de recevoir ? Envoie le montant entier en F CFA. "
                "Tu peux aussi dicter uniquement le montant dans un vocal. « annuler » pour quitter."
            )
        ],
        None,
    )


def handle(store, sender, state, command, action, app_url=""):
    if action == "payment" or command in {"3", "paiement", "ajouter un paiement"}:
        return (
            {"mode": "payment_select"},
            [text("Envoie la référence WT-… ou le nom du client pour choisir l’accord.")],
            None,
        )
    if action == "paycancel":
        return {}, [text("Paiement annulé. Aucun versement enregistré.")], None
    if action.startswith("payconfirm:"):
        op = state.get("payment")
        if not op or action != "payconfirm:" + op["id"]:
            return (
                state,
                [text("Ce paiement a expiré ou a déjà été enregistré. Utilise le dernier résumé.")],
                None,
            )
        row = store.get_agreement(sender, op["agreement_id"])
        if row is None or row["balance"] is None or row["paid"] != op["expected_paid"] or op["amount"] > row["balance"]:
            return (
                {},
                [
                    text(
                        "Le solde a changé. Recommence pour vérifier le nouveau montant. Aucun paiement ajouté."
                    )
                ],
                None,
            )
        return (
            {},
            [
                text(
                    f"✅ Paiement enregistré : {money(op['amount'])}\n"
                    f"{row['reference']} · {row['client']}\n"
                    f"Reste : {money(row['balance'] - op['amount'])}"
                ),
                buttons("Consulter le détail", [("detail:" + row["id"], "Voir l’historique")]),
            ],
            op,
        )
    if action.startswith("payment:"):
        row = store.get_agreement(sender, action.partition(":")[2])
        return start(row) if row else ({}, [text("Accord introuvable dans ton carnet.")], None)
    if action.startswith(("detail:", "history:")):
        parts = action.split(":")
        try:
            page = max(0, int(parts[2])) if parts[0] == "history" else 0
        except (ValueError, IndexError):
            page = 0
        return state, detail(store, sender, parts[1], page, app_url), None
    match = re.fullmatch(r"(historique|detail|détail)\s+(\S+)", command)
    if match:
        return state, detail(store, sender, match[2], 1 if match[1] == "historique" else 0, app_url), None
    return None
