"""Copie de l’accord à envoyer au client depuis le WhatsApp du commerçant.

Le bot ne contacte pas le client : il propose un bouton-lien wa.me qui ouvre la discussion
du commerçant avec son client, la copie déjà écrite. Le commerçant n’a plus qu’à envoyer.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo
from urllib.parse import quote

from .domain import Draft


# Longueur prudente pour un bouton-lien WhatsApp.
MAX_URL = 2000


def _money(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " F CFA"


money = _money


def short_date(value) -> str:
    """2033-05-18 → 18/05/2033 ; une valeur illisible est rendue telle quelle."""
    try:
        return (value if isinstance(value, date) else date.fromisoformat(str(value))).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return str(value)


def client_reminder(row: dict, amount: int, due) -> str:
    """Rappel d’échéance que le commerçant envoie au client depuis son propre WhatsApp."""
    first_name = (row.get("client_name") or "").strip()
    lines = [f"Bonjour {first_name}," if first_name else "Bonjour,", ""]
    line = f"Petit rappel : il reste {_money(amount)} à payer le {short_date(due)}"
    if row.get("product"):
        line += f" pour {row['product']}"
    lines += [line + ".", f"Référence : {row['reference']}", "", "Merci !"]
    return "\n".join(lines)


def reminder_link(phone, message: str) -> str | None:
    """Lien wa.me vers le client, message prérempli ; None sans numéro exploitable."""
    phone = (phone or "").lstrip("+")
    if not phone.isdigit():
        return None
    return f"https://wa.me/{phone}?text=" + quote(message, safe="")


def _draft(data: dict) -> Draft:
    return Draft.model_validate({key: data.get(key) for key in Draft.model_fields if key in data})


def _terms(draft: Draft) -> list[str]:
    """Conditions convenues, une ligne par élément connu."""
    terms = []
    if draft.product:
        terms.append(f"• Objet : {draft.product}")
    if draft.total is not None:
        terms.append(f"• Prix total : {_money(draft.total)}")
    if draft.paid is not None:
        terms.append(f"• Déjà payé : {_money(draft.paid)}")
    if draft.balance is not None:
        terms.append(f"• Reste à payer : {_money(draft.balance)}")
    if draft.installments:
        terms.append("• Échéancier :")
        for item in draft.installments:
            parts = [item.due_date.strftime("%d/%m/%Y") if item.due_date else None,
                     _money(item.amount) if item.amount is not None else None, item.label]
            terms.append("   – " + " · ".join(part for part in parts if part))
    elif draft.due_date:
        terms.append(f"• Date de paiement prévue : {draft.due_date.strftime('%d/%m/%Y')}")
    if not terms and draft.key_points:
        # Simple note sans montant : le résumé tient lieu de récapitulatif.
        terms.append(f"• {draft.key_points}")
    return terms


def client_copy(data: dict, reference: str, made_on: date) -> str:
    """Récapitulatif clair des éléments convenus ; ce qui est inconnu n’est pas écrit."""
    draft = _draft(data)
    first_name = (draft.client or "").strip()
    lines = [f"Bonjour {first_name}," if first_name else "Bonjour,", ""]
    lines.append(f"Voici le récapitulatif de notre accord du {made_on.strftime('%d/%m/%Y')} :")
    lines += _terms(draft)
    lines += [
        "",
        f"Référence : {reference}",
        "Merci de me signaler toute erreur en répondant à ce message.",
        "",
        "Accord noté avec Wuumtaaba.",
    ]
    return "\n".join(lines)


def update_copy(data: dict, reference: str, payment: int | None, changed: bool) -> str:
    """Message après une mise à jour : versement reçu, solde, et nouvelles conditions si elles ont changé."""
    draft = _draft(data)
    first_name = (draft.client or "").strip()
    lines = [f"Bonjour {first_name}," if first_name else "Bonjour,", ""]
    if payment:
        lines.append(f"J’ai bien reçu votre paiement de {_money(payment)}. Merci !")
        if draft.balance == 0:
            lines.append("Tout est réglé pour notre accord.")
        elif draft.balance is not None:
            lines.append(f"Il reste {_money(draft.balance)} à payer.")
            today = datetime.now(ZoneInfo("Africa/Ouagadougou")).date()
            upcoming = [i for i in draft.installments if i.due_date and i.due_date >= today]
            if upcoming:
                lines.append(f"Prochaine échéance : {upcoming[0].due_date.strftime('%d/%m/%Y')}.")
            elif draft.due_date:
                lines.append(f"Date de paiement prévue : {draft.due_date.strftime('%d/%m/%Y')}.")
    if changed and not (payment and draft.balance == 0):
        if payment:
            lines.append("")
        lines += ["Voici notre accord mis à jour :"] + _terms(draft)
    lines += ["", f"Référence : {reference}", "", "Accord noté avec Wuumtaaba."]
    return "\n".join(lines)


def share_link(data: dict, reference: str, made_on: date, message: str | None = None) -> str | None:
    """Lien wa.me vers le client avec le message déjà écrit ; None sans numéro."""
    phone = (data.get("client_phone") or "").lstrip("+")
    if not phone.isdigit():
        return None
    body = message or client_copy(data, reference, made_on)
    url = f"https://wa.me/{phone}?text=" + quote(body, safe="")
    if len(url) > MAX_URL:
        # Échéancier très long : la copie garde les montants et renvoie au détail pour les dates.
        shorter = {**data, "installments": []}
        url = f"https://wa.me/{phone}?text=" + quote(
            client_copy(shorter, reference, made_on) + "\nLe détail des échéances suit dans un prochain message.",
            safe="")  # sans échéancier, la copie reste bornée (objet 200 et résumé 500 caractères)
    return url


def send_to_client_button(data: dict, reference: str, made_on: date, message: str | None = None,
                          intro: str | None = None) -> dict | None:
    """Message WhatsApp avec un bouton-lien qui ouvre la discussion avec le client ; None sans numéro."""
    url = share_link(data, reference, made_on, message)
    if url is None:
        return None
    return {
        "type": "interactive",
        "interactive": {
            "type": "cta_url",
            "body": {
                "text": intro or "📤 Envoie une copie de l’accord à ton client. Le bouton ouvre votre "
                "discussion avec le message déjà écrit : il te reste à appuyer sur Envoyer."
            },
            "action": {"name": "cta_url", "parameters": {"display_text": "Envoyer au client", "url": url}},
        },
    }

