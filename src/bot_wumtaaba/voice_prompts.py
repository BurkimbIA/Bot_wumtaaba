"""Consignes fixes du parcours, envoyées en texte dans les deux langues.

Le parcours mooré n'envoie plus de vocaux préenregistrés.
"""

# Clé -> consigne complète, et légende courte.
PROMPTS = {
    "entry": (
        "Raconte ce qui s’est passé avec ton client dans un vocal, comme tu veux : "
        "qui, quoi, combien, quand. Tu pourras en ajouter d’autres plus tard.",
        "🎙️ Raconte ta vente dans un vocal.",
    ),
    "ask_client": (
        "Quel nom veux-tu noter pour reconnaître ce client dans ton carnet ? Son nom suffit. "
        "Pour lui envoyer une copie depuis ton WhatsApp, tu peux ajouter son numéro avec son accord. "
        "Tu peux aussi appuyer sur « Passer ».",
        "Le nom seul suffit. Avec son accord, ajoute son numéro pour lui envoyer une copie "
        "depuis ton WhatsApp. Tu peux aussi appuyer sur « Passer ».",
    ),
    "paid_exceeds": (
        "Ce qui est payé dépasse le prix. Redis le prix ou le montant payé.",
        "⚠️ Avance supérieure au prix",
    ),
    "retry": ("Je n’ai pas compris. Renvoie ton vocal.", "🔁 Renvoie ton vocal"),
    "review": (
        "Voici ce que j’ai compris. Si c’est juste, appuie sur Enregistrer. "
        "Sinon, envoie un autre vocal pour corriger.",
        "✅ Vérifie puis enregistre",
    ),
    "saved": ("L’accord est enregistré.", "✅ Accord enregistré"),
    "update": (
        "Dis ce qui a changé : un paiement reçu, une nouvelle date, un prix, un détail. "
        "Envoie un vocal ou écris-le.",
        "✏️ Dis ce qui a changé",
    ),
}

# Une seule relance, pour identifier le client : nom et numéro écrits ensemble, ou fiche
# contact de l’annuaire. Le reste est facultatif et vient du récit libre.
FIELD_PROMPTS = {"client": "ask_client"}


def missing_field(draft, skipped=()) -> str | None:
    """« client » si le nom ou le numéro manque et que la question n’a pas encore été posée."""
    if "client" not in skipped and (not draft.client or not draft.client_phone):
        return "client"
    return None


def split_name_and_phone(body: str) -> tuple[str | None, str | None]:
    """« Moussa Sankara 70 12 34 56 » -> (« Moussa Sankara », « 70 12 34 56 »)."""
    import re

    match = re.search(r"(?:\+|00)?\d[\d\s().-]*\d", body)
    phone = match.group(0) if match else None
    rest = body[: match.start()] + " " + body[match.end() :] if match else body
    rest = re.sub(r"(?i)\b(?:t[ée]l(?:[ée]phone)?|num[ée]ro|contact|nom)\b\s*:?", " ", rest)
    name = re.sub(r"\s+", " ", re.sub(r"[,;:/|]+", " ", rest)).strip(" -.") or None
    return (name[:100] if name else None), phone


def caption(key: str) -> str:
    return PROMPTS[key][1]
