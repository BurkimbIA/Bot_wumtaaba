"""Copie de l’accord à envoyer au client depuis le WhatsApp du commerçant.

Le bot ne contacte pas le client : il propose un bouton-lien wa.me qui ouvre la discussion
du commerçant avec son client, la copie déjà écrite. Le commerçant n’a plus qu’à envoyer.
"""

from datetime import date
from urllib.parse import quote

from .domain import Draft


# Longueur prudente pour un bouton-lien WhatsApp.
MAX_URL = 2000


def _money(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " F CFA"


def client_copy(data: dict, reference: str, made_on: date) -> str:
    """Récapitulatif clair des éléments convenus ; ce qui est inconnu n’est pas écrit."""
    draft = Draft.model_validate({key: data.get(key) for key in Draft.model_fields if key in data})
    first_name = (draft.client or "").strip()
    lines = [f"Bonjour {first_name}," if first_name else "Bonjour,", ""]
    lines.append(f"Voici le récapitulatif de notre accord du {made_on.strftime('%d/%m/%Y')} :")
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
    lines += terms
    lines += [
        "",
        f"Référence : {reference}",
        "Merci de me signaler toute erreur en répondant à ce message.",
        "",
        "Accord noté avec Wuumtaaba.",
    ]
    return "\n".join(lines)


def send_to_client_button(data: dict, reference: str, made_on: date) -> dict | None:
    """Message WhatsApp avec un bouton-lien qui ouvre la discussion avec le client ; None sans numéro."""
    phone = (data.get("client_phone") or "").lstrip("+")
    if not phone.isdigit():
        return None
    url = f"https://wa.me/{phone}?text=" + quote(client_copy(data, reference, made_on), safe="")
    if len(url) > MAX_URL:
        # Échéancier très long : la copie garde les montants et renvoie au détail pour les dates.
        shorter = {**data, "installments": []}
        url = f"https://wa.me/{phone}?text=" + quote(
            client_copy(shorter, reference, made_on) + "\nLe détail des échéances suit dans un prochain message.",
            safe="")  # sans échéancier, la copie reste bornée (objet 200 et résumé 500 caractères)
    return {
        "type": "interactive",
        "interactive": {
            "type": "cta_url",
            "body": {
                "text": "📤 Envoie une copie de l’accord à ton client. Le bouton ouvre votre "
                "discussion avec le message déjà écrit : il te reste à appuyer sur Envoyer."
            },
            "action": {"name": "cta_url", "parameters": {"display_text": "Envoyer au client", "url": url}},
        },
    }

