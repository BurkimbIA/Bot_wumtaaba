"""Consignes vocales fixes du parcours mooré.

Chaque consigne est un enregistrement humain rangé dans ``prompts/moore/<clé>.mp3``.
Les fichiers livrés sont provisoires (voix française de synthèse) : les remplacer par
les enregistrements mooré, même nom de fichier, sans changer le code.
"""

from pathlib import Path

PROMPTS_DIR = Path(__file__).with_name("prompts") / "moore"

# Clé -> sens à enregistrer en mooré, et légende courte affichée sous le vocal.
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
    # Pas encore enregistré en mooré : sans fichier, la phrase part en texte.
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


async def prompt_audio(whatsapp, key: str) -> dict:
    """Message audio WhatsApp pour une consigne enregistrée."""
    data = (PROMPTS_DIR / f"{key}.mp3").read_bytes()
    media_id = await whatsapp.upload_audio(data, f"{key}.mp3", "audio/mpeg")
    return {"type": "audio", "audio": {"id": media_id}}
