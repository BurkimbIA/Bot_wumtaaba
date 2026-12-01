"""Parcours WhatsApp courts, avec validation explicite avant sauvegarde."""

import json
import re
from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo
from uuid import uuid4

import httpx

from . import payments
from .agreement_voice import moore_spoken_summary, pieces, spoken_summary, translate_all
from .clients import MediaError
from .domain import Draft, buttons, chunks, display_name, menu, money_line, text
from .media import archive_audio, join_voice_parts
from .mobile import pairing_operation
from .client_copy import send_to_client_button, update_copy
from .voice_prompts import FIELD_PROMPTS, PROMPTS, caption, missing_field, split_name_and_phone


def normalize_phone(value: str, sender: str = "") -> str | None:
    """Numéro tapé ou partagé -> chiffres internationaux.

    8 chiffres = Burkina Faso (+226). 0 suivi de 9 chiffres = France (+33), seulement si le
    commerçant a lui-même un numéro français ; ailleurs ce format est ambigu.
    """
    phone = re.sub(r"[\s().-]", "", value or "")
    if re.fullmatch(r"(?:\+|00)[1-9]\d{7,14}", phone):
        return phone[2:] if phone.startswith("00") else phone[1:]
    if re.fullmatch(r"\d{8}", phone):
        return "226" + phone
    if re.fullmatch(r"0[1-9]\d{8}", phone) and sender.startswith("33"):
        return "33" + phone[1:]
    return None


PHONE_IN_STORY = re.compile(
    r"(?<![\d\w])((?:\+|00)\d{1,3}[ .-]?)?\d{2}(?:[ .-]?\d{2}){3,4}(?![\d])(?!\s*(?:f\b|fcfa|francs?\b|cfa))",
    re.IGNORECASE,
)


def phone_in_story(body: str, sender: str = "") -> str | None:
    """Numéro écrit dans le récit (« 70 12 34 56 ») ; un montant suivi de F/francs est ignoré."""
    for match in PHONE_IN_STORY.finditer(body or ""):
        number = normalize_phone(match.group(0), sender)
        if number:
            return number
    return None


async def extract_draft(intelligence, body: str, current: dict, sender: str = "") -> Draft:
    """Récit ou correction -> brouillon ; partagé par WhatsApp et l’application."""
    draft = await intelligence.extract(body, current)
    if not draft.client_phone:
        # Gemini n’invente pas d’indicatif : le code reconnaît un numéro local écrit dans le récit.
        number = phone_in_story(body, sender)
        if number:
            draft = Draft.model_validate({**draft.model_dump(mode="json"), "client_phone": number})
    return draft


async def merge_update(intelligence, body: str, current: Draft, sender: str = "") -> Draft:
    """Ce qui a changé, appliqué à l’état courant ; ValueError si le résultat est invalide."""
    draft, payment = await intelligence.extract_update(body, current.model_dump(mode="json"))
    data = draft.model_dump(mode="json")
    # Gemini n’invente pas d’indicatif : un numéro local dicté est reconnu par le code.
    number = phone_in_story(body, sender)
    if number and number != current.client_phone:
        data["client_phone"] = number
    elif not draft.client_phone:
        data["client_phone"] = current.client_phone
    if payment:
        data["paid"] = (draft.paid or 0) + payment
        if draft.total is None and draft.remaining is not None:
            data["remaining"] = max(0, draft.remaining - payment)
    return Draft.model_validate(data)


def update_message(updated: dict, reference: str, before: Draft, after: Draft) -> str | None:
    """Message prêt pour le client après une mise à jour ; None si rien ne le concerne."""
    received = (after.paid or 0) - (before.paid or 0) or None
    changed = any(
        getattr(before, field) != getattr(after, field)
        for field in Draft.model_fields
        if field not in {"paid", "remaining", "key_points"}
    )
    return update_copy(updated, reference, received, changed) if received or changed else None


WELCOME = (
    "Bonjour 👋 Je suis Wuumtaaba, l’assistant de BurkimbIA. "
    "Raconte-moi ta vente à crédit, par écrit ou en vocal, en français ou en mooré. "
    "Tu vérifies le résumé, puis tu décides si tu veux enregistrer l’accord.\n\n"
    "Pour essayer, choisis « Nouvel accord » et prends un exemple inventé, sans donner de numéro."
)


class Conversation:
    def __init__(self, settings, whatsapp, intelligence, store, media=None, burkimbia=None):
        self.settings = settings
        self.media = media
        self.whatsapp = whatsapp
        self.intelligence = intelligence
        self.store = store
        self.burkimbia = burkimbia

    async def handle(self, sender: str, message: dict, state: dict):
        state = deepcopy(state)
        kind = message.get("type")
        body = message.get("text", {}).get("body", "").strip() if kind == "text" else ""
        action = (
            message.get("interactive", {})
            .get("button_reply", message.get("interactive", {}).get("list_reply", {}))
            .get("id", "")
        )
        completion = message.get("interactive", {}).get("nfm_reply", {})
        if completion and kind == "interactive":
            try:
                payload = json.loads(completion.get("response_json", ""))
            except (TypeError, ValueError):
                payload = {}
            if isinstance(payload, dict) and str(payload.get("flow_token", "")).startswith("agreements:"):
                return state, [], None
        command = body.casefold()
        public_access = getattr(self.settings, "public_access", False)
        customer_only = (
            not public_access
            and sender not in self.settings.senders
            and self.store.is_known_customer(sender)
        )
        customer_help = text(
            "Tu peux envoyer un vocal à transcrire. Pour autoriser les rappels, "
            "envoie ACCEPTER WT-référence ; pour les retirer : REFUSER WT-référence. "
            "STOP désactive tous les rappels pour ton numéro ; « rappels oui » les réactive. "
            "Après STOP, confirme aussi chaque référence avec ACCEPTER."
        )
        if customer_only:
            # A merchant draft from an earlier role must never permit customer-side creation.
            state = {}
        if command == "stop":
            self.store.set_reminders_enabled(sender, False)
            return (
                {},
                [
                    text(
                        "Conversation arrêtée et rappels désactivés pour ton numéro. "
                        + (
                            "Pour reprendre : « rappels oui », puis ACCEPTER suivi de chaque référence."
                            if customer_only
                            else "Écris « menu » pour reprendre, ou « rappels oui » pour "
                            "réactiver tes rappels commerçant."
                        )
                    )
                ],
                None,
            )
        if command == "rappels oui" and (
            public_access or sender in self.settings.senders or customer_only
        ):
            self.store.set_reminders_enabled(sender, True)
            return (
                state,
                [
                    text(
                        "Rappels réactivés pour ton numéro. Pour un accord où tu es client, "
                        "envoie aussi ACCEPTER suivi de sa référence."
                    )
                ],
                None,
            )
        consent = re.fullmatch(r"(accepter|refuser)\s+(?:wt-)?([a-f0-9]{8})", command)
        if consent:
            granted = consent[1] == "accepter"
            matched = self.store.set_customer_consent(sender, "WT-" + consent[2].upper(), granted)
            reply = (
                (
                    (
                        "Consentement enregistré pour cette référence. Si tu as envoyé STOP, "
                        "envoie aussi « rappels oui » pour réactiver ton numéro. "
                        "REFUSER suivi de la référence retire ce consentement."
                    )
                    if granted
                    else "Rappels refusés pour cette référence."
                )
                if matched
                else "Référence introuvable pour ton numéro. Vérifie avec le commerçant."
            )
            if matched and granted and not self.store.reminders_enabled(sender):
                reply = (
                    "Consentement enregistré, mais tes rappels restent désactivés après STOP. "
                    "Envoie « rappels oui » pour réactiver ton numéro."
                )
            return state, [text(reply)], None
        if customer_only and kind != "audio" and not action.startswith(("audio:", "refuse:")):
            return {}, [customer_help], None
        if command in {"application", "appli"}:
            operation, code = pairing_operation(sender)
            return (
                state,
                [
                    text(
                        "*Connecter l’application Wuumtaaba*\n"
                        "Ton code personnel (valable 5 minutes, une seule utilisation) :\n"
                        + code
                        + "\nSaisis-le uniquement dans ton application. Ne le partage pas.\n"
                        "« deconnecter application » révoque tous les appareils."
                    )
                ],
                operation,
            )
        if command in {"deconnecter application", "déconnecter application"}:
            return (
                state,
                [text("Tous tes accès à l’application ont été déconnectés.")],
                {"_operation": "mobile_revoke"},
            )
        if state.get("mode") == "update" and action.startswith(("detail:", "history:", "list:")):
            # Quitter vers une fiche ou la liste abandonne la mise à jour en cours.
            state = {}
        update_result = await self._update_action(sender, action, state)
        if update_result is not None:
            return update_result
        payment_result = payments.handle(
            self.store, sender, state, command, action,
            app_url=getattr(self.settings, "app_agreement_url", ""),
        )
        if payment_result is not None:
            return payment_result
        if (
            body
            and state.get("mode") in {"payment_select", "payment_amount"}
            and command not in {"menu", "annuler", "bonjour", "salut"}
        ):
            state.pop("pending_audio", None)
            return payments.prepare(self.store, sender, state, body)
        settled = re.fullmatch(r"(?:regle|réglé|paye|payé)\s+(?:wt-)?([a-f0-9]{8})", command)
        if settled:
            matched = self.store.settle_agreement(sender, "WT-" + settled[1].upper())
            return (
                state,
                [
                    text(
                        "Accord marqué réglé : versement du solde ajouté à l’historique et rappels annulés."
                        if matched
                        else "Aucun accord correspondant dans ton carnet."
                    )
                ],
                None,
            )
        if command == "calendrier":
            records = self.store.calendar_for(sender)
            lines = ["*Ton calendrier d’échéances*"]
            for record in records:
                lines.append(
                    f"{record['due_date']} — {record['client']} — "
                    f"WT-{record['id'][:8].upper()} — {record.get('status', 'prévu')}"
                )
            if not records:
                lines.append("Aucune échéance à venir.")
            return state, chunks("\n".join(lines)), None
        if command in {"menu", "annuler", "bonjour", "salut"}:
            return (
                {},
                [
                    menu(
                        "Brouillon annulé. Que souhaites-tu faire ?"
                        if state
                        else WELCOME
                    )
                ],
                None,
            )
        if action == "new" or command in {"1", "nouvel accord", "nouveau"}:
            state = {"mode": "draft", "draft": {}, "language_choice": uuid4().hex}
            return state, [self._language_menu(state)], None
        if state.get("language_choice"):
            aliases = {
                "français": "french",
                "francais": "french",
                "french": "french",
                "mooré": "moore",
                "moore": "moore",
            }
            language = aliases.get(command)
            if action.startswith("language:"):
                parts = action.split(":")
                if len(parts) == 3 and parts[2] == state["language_choice"]:
                    language = parts[1]
            if language not in {"french", "moore"}:
                return state, [self._language_menu(state)], None
            state.pop("language_choice")
            state["language"] = language
            if language == "moore":
                # Pas de vocal d’accueil : l’utilisateur enregistre directement son récit.
                return state, [text(caption("entry"))], None
            return state, [text("🎙️ " + PROMPTS["entry"][0] + "\nÉcris « annuler » pour quitter.")], None
        if action.startswith("language:"):
            return state, [text("Ce choix de langue a expiré. Reprends avec Nouvel accord.")], None
        asking_client = state.get("mode") == "draft" and state.get("asking") == "client"
        if kind == "contacts" and state.get("mode") == "draft" and state.get("draft") is not None:
            # Fiche partagée depuis l’annuaire : numéro, et nom si le récit n’en donnait pas.
            for contact in message.get("contacts", []):
                name = (contact.get("name") or {}).get("formatted_name", "").strip()[:100] or None
                for phone in contact.get("phones", []):
                    if not isinstance(phone, dict):
                        continue
                    # wa_id est déjà international, sans « + ».
                    wa_id = phone.get("wa_id")
                    number = normalize_phone("+" + wa_id if wa_id else phone.get("phone") or "", sender)
                    if number:
                        return await self._set_client(state, message, name, number)
            if asking_client:
                return state, [buttons(
                    "Ce contact n’a pas de numéro utilisable. Écris simplement le nom du client "
                    "ou appuie sur « Passer ».",
                    [("skip:client", "Passer"), ("new", "Recommencer")],
                )], None
            return state, [text("Ce contact n’a pas de numéro utilisable. Tu peux continuer ton récit sans numéro.")], None
        if body and asking_client and state.get("draft") is not None:
            # Réponse écrite à « qui est le client ? » : nom et numéro lus sans modèle.
            name, raw_phone = split_name_and_phone(body)
            number = normalize_phone(raw_phone, sender) if raw_phone else None
            if raw_phone and not number:
                return (
                    state,
                    [
                        buttons(
                            "Numéro non reconnu. Le nom seul suffit, ou tu peux appuyer sur « Passer ». "
                            "Si le client est d’accord, écris les 8 chiffres de son numéro au Burkina "
                            "ou ajoute l’indicatif pour un autre pays.",
                            [("skip:client", "Passer"), ("new", "Recommencer")],
                        )
                    ],
                    None,
                )
            return await self._set_client(state, message, name, number, prefer_name=True)
        if body and state.get("confirmation") and state.get("draft") is not None:
            number = normalize_phone(body, sender)
            if number:
                return await self._set_client(state, message, None, number)
        if action.startswith("skip:"):
            field = action.partition(":")[2]
            if state.get("mode") != "draft" or state.get("asking") != field:
                return state, [text("Cette question a expiré. Réponds à la dernière question reçue.")], None
            state["skipped"] = sorted({*state.get("skipped", []), field})
            draft = Draft.model_validate(state.get("draft", {}))
            return await self._next(draft, state, [], message)
        if action.startswith("read:"):
            return await self._read_summary(sender, message, state, action)
        if action == "help" or command == "aide":
            return (
                state,
                [
                    text(
                        "1 — Nouvel accord : choisis français ou mooré, décris ta vente puis vérifie le résumé.\n"
                        "« Écouter » : lecture facultative du résumé avant de confirmer.\n"
                        "2 — Mes accords : consulte tes accords enregistrés.\n"
                        "« historique WT-référence » : détail des versements.\n"
                        "« application » : connecter ton carnet mobile.\n"
                        "« calendrier » : échéances à venir.\n"
                        "« réglé WT-référence » : clôturer un accord et annuler ses rappels.\n"
                        "« STOP » : désactiver tes rappels ; « rappels oui » : les réactiver.\n"
                        "« menu » ou « annuler » : abandonner le brouillon.\n\n"
                        "Les accords sont des notes personnelles, pas une validation du client. "
                        "Les textes sont analysés par Google Gemini. Les vocaux sont traités directement "
                        "et conservés en privé avec leur transcription. La voix française utilise Google Gemini ; "
                        "le mooré utilise BurkimbIA pour transcrire et traduire avant extraction par Gemini. "
                        + (
                            f"Historique conservé {self.settings.retention_days} jours. "
                            if self.settings.retention_days
                            else "Historique conservé sans purge automatique. "
                        )
                        + f"Assistance : {self.settings.support_contact}."
                    ),
                    menu(),
                ],
                None,
            )
        if action.startswith("list:") or command in {"2", "mes accords"}:
            try:
                offset = max(0, int(action.split(":", 1)[1])) if action else 0
            except ValueError:
                return state, [menu()], None
            page = 9  # 10 lignes au maximum dans une liste WhatsApp
            records = self.store.list_agreements(sender, offset=offset, limit=page + 1)
            if not records:
                return state, [menu("Aucun accord enregistré sur cette page.")], None
            rows = []
            for record in records[:page]:
                draft = Draft.model_validate(
                    {key: record[key] for key in Draft.model_fields if key in record}
                )
                name = display_name(record.get("client"), record.get("client_family_name"))
                rows.append(
                    {
                        "id": "detail:" + record["id"],
                        "title": name[:24],
                        "description": (
                            (record.get("product") or "Produit non renseigné")[:40]
                            + " · reste "
                            + payments.money(draft.balance)
                        )[:72],
                    }
                )
            if len(records) > page:
                rows.append({"id": f"list:{offset + page}", "title": "Suivants ▸",
                             "description": "Voir les accords suivants"})
            replies = [
                {
                    "type": "interactive",
                    "interactive": {
                        "type": "list",
                        "body": {"text": "📒 *Mes accords*\nChoisis un client pour voir son accord."},
                        "action": {
                            "button": "Voir les accords",
                            "sections": [{"title": "Clients", "rows": rows}],
                        },
                    },
                }
            ]
            return state, replies, None
        if action.startswith("confirm:"):
            token = action.partition(":")[2]
            if not state.get("confirmation") or token != state["confirmation"]:
                return state, [text("Ce résumé a expiré. Utilise le dernier résumé reçu.")], None
            draft = Draft.model_validate(state.get("draft", {}))
            if draft.question():
                return state, [text(draft.question())], None
            agreement = {
                "id": token,
                **draft.model_dump(mode="json"),
                "language": state.get("language", "french"),
            }
            reference = "WT-" + token[:8].upper()
            if state.get("mode") == "draft":
                # Une ligne ; la consigne ACCEPTER seulement si des rappels sont possibles.
                line = f"✅ Accord enregistré · {reference}"
                if draft.client_phone and draft.due_date and draft.balance:
                    line += f"\nPour les rappels, le client envoie : ACCEPTER {reference}"
                today = datetime.now(ZoneInfo("Africa/Ouagadougou")).date()
                share = send_to_client_button(agreement, reference, today)
                return {}, [text(line)] + ([share] if share else []) + [menu()], agreement
            saved = []
            return (
                {},
                saved
                + [
                    text(
                        "✅ Accord enregistré. Réf. WT-"
                        + token[:8].upper()
                        + (
                            "\nÉchéance ajoutée au calendrier. Les rappels aux deux numéros "
                            "seront activés seulement après accord du client."
                            if draft.due_date and draft.balance is not None
                            else "\nEnregistré avec les informations disponibles. "
                            "Aucun rappel programmé sans date et montants renseignés."
                        )
                        + (
                            "\nDemande au client d’envoyer depuis son numéro : ACCEPTER WT-"
                            + token[:8].upper()
                            + " à ce bot."
                            if draft.client_phone
                            else "\nSans numéro client, aucun rappel n’est envoyé."
                        )
                    ),
                    menu(),
                ],
                agreement,
            )
        if action.startswith(("audio:", "refuse:")):
            state.pop("pending_audio", None)
            return state, [text("Cette demande audio a expiré. Renvoie ton vocal.")], None
        if kind == "audio":
            # A new voice correction invalidates any older payment summary immediately.
            state.pop("payment", None)
            media_id = message.get("audio", {}).get("id", "")
            if not media_id.isdigit():
                return (
                    state,
                    [text("Ce vocal est invalide. Renvoie une note vocale WhatsApp.")],
                    None,
                )
            state.pop("pending_audio", None)
            state.pop("confirmation", None)
            language = (
                state.get("language", "french") if state.get("mode") in {"draft", "update"} else "french"
            )
            pending = {
                "id": media_id,
                "message_id": message.get("id") or uuid4().hex,
                "language": language,
            }
            try:
                audio = await self.whatsapp.audio(pending["id"])
                metadata = await archive_audio(
                    self.media, pending["message_id"], audio[0], audio[2]
                )
                language = pending.get("language", "french")
                metadata.update(
                    {
                        "media_id": pending["id"],
                        "language": language,
                        "provider": "burkimbia" if language == "moore" else "gemini",
                    }
                )
                self.store.record_media(pending["message_id"], metadata=metadata)
                if language == "moore":
                    if self.burkimbia is None:
                        raise MediaError(
                            "Les modèles mooré ne sont pas configurés. Réessaie plus tard."
                        )
                    transcript = await self.burkimbia.transcribe(*audio, language="moore")
                else:
                    transcript = await self.intelligence.transcribe(*audio)
                self.store.record_media(
                    pending["message_id"], metadata={"status": "transcribed"}, transcript=transcript
                )
            except (MediaError, ValueError, httpx.HTTPError, OSError) as error:
                self.store.record_media(
                    pending["message_id"],
                    metadata={
                        "media_id": pending["id"],
                        "status": "failed",
                        "error": type(error).__name__,
                    },
                )
                state.pop("pending_audio", None)
                return (
                    state,
                    [
                        text(
                            str(error)
                            if isinstance(error, MediaError)
                            else "Impossible de traiter ce vocal. Renvoie-le pour réessayer."
                        )
                    ],
                    None,
                )
            state.pop("pending_audio", None)
            # En mooré, la transcription et la traduction restent internes (archivées, non affichées).
            # Dans un brouillon, la transcription reste interne (archivée, non affichée).
            prefix = [] if state.get("mode") in {"draft", "update"} else chunks(
                (
                    "🎙️ *Transcription mooré — BurkimbIA*\n"
                    if language == "moore"
                    else "🎙️ *Transcription française*\n"
                )
                + transcript
            )
            # A transcription never creates an agreement without a draft + confirmation.
            if state.get("mode") == "payment_amount":
                new_state, replies, operation = payments.prepare(
                    self.store, sender, state, transcript
                )
                return new_state, prefix + replies, operation
            if state.get("mode") == "update":
                return await self._update_from(transcript, state, prefix, sender, pending["message_id"])
            if state.get("mode") != "draft":
                return state, prefix + [customer_help if customer_only else menu()], None
            if language == "moore":
                try:
                    french = await translate_all(self.burkimbia, transcript, "moore", "french")
                    self.store.record_media(
                        pending["message_id"],
                        metadata={"translation_french": french, "status": "translated"},
                    )
                except (MediaError, ValueError, httpx.HTTPError) as error:
                    return (
                        state,
                        prefix
                        + [
                            text(
                                str(error)
                                if isinstance(error, MediaError)
                                else "La traduction n’a pas abouti. Renvoie un message plus court. Aucun accord enregistré."
                            )
                        ],
                        None,
                    )
                return await self._extract(french, state, prefix, message, sender)
            return await self._extract(transcript, state, prefix, message, sender)
        if body and state.get("mode") == "update":
            return await self._update_from(body, state, [], sender)
        if body and state.get("mode") == "draft":
            state.pop("pending_audio", None)
            state.pop("confirmation", None)
            if state.get("language") == "moore":
                try:
                    french = await translate_all(self.burkimbia, body, "moore", "french")
                except (MediaError, ValueError, httpx.HTTPError) as error:
                    return (
                        state,
                        [
                            text(
                                str(error)
                                if isinstance(error, MediaError)
                                else "La traduction n’a pas abouti. Aucun accord enregistré."
                            )
                        ],
                        None,
                    )
                return await self._extract(french, state, [], message, sender)
            return await self._extract(body, state, [], message, sender)
        if action:
            return (
                state,
                [text("Ce bouton n’est plus disponible. Écris « menu » pour reprendre.")],
                None,
            )
        return state, [menu(WELCOME)], None

    async def _extract(self, body, state, replies, message=None, sender=""):
        # Toute correction invalide le bouton du résumé précédent.
        state.pop("confirmation", None)
        asking = state.pop("asking", None)
        if asking == "client":
            # Une seule question : après une réponse vocale, on ne la repose pas.
            state["skipped"] = sorted({*state.get("skipped", []), "client"})
        if asking in FIELD_PROMPTS:
            # Une réponse courte (« Awa », « demain ») n’a de sens qu’avec la question posée.
            body = f"Réponse à la question « {PROMPTS[FIELD_PROMPTS[asking]][0]} » : {body}"
        try:
            draft = await extract_draft(self.intelligence, body, state.get("draft", {}), sender)
        except MediaError as error:
            return state, replies + [text(str(error))], None
        except (ValueError, httpx.HTTPError):
            return (
                state,
                replies
                + [
                    text(
                        "Impossible de préparer le résumé. "
                        "Renvoie ta description ou ta correction. Aucun accord enregistré."
                    )
                ],
                None,
            )
        state["draft"] = draft.model_dump(mode="json")
        return await self._next(draft, state, replies, message or {})

    async def _update_action(self, sender, action, state):
        """Boutons de la mise à jour d’un accord enregistré ; None si l’action n’en relève pas."""
        if action.startswith("update:"):
            row = self.store.get_agreement(sender, action.partition(":")[2])
            if row is None:
                return {}, [text("Accord introuvable dans ton carnet.")], None
            new_state = {
                "mode": "update",
                "agreement_id": row["id"],
                "language": row.get("language") or "french",
                "before": Draft.of(row).model_dump(mode="json"),
            }
            voice = await self._voice("update", new_state)
            name = display_name(row.get("client"), row.get("client_family_name"))
            ask = f"*{name}* · {row['reference']}\n" + voice[-1]["text"]["body"]
            return new_state, voice[:-1] + [buttons(ask, [("upcancel", "Annuler")])], None
        if action == "upcancel":
            identifier = state.get("agreement_id") if state.get("mode") == "update" else None
            app_url = getattr(self.settings, "app_agreement_url", "")
            replies = payments.detail(self.store, sender, identifier, app_url=app_url) if identifier else [menu()]
            return {}, [text("Mise à jour annulée. Rien n’a été modifié.")] + replies, None
        if not action.startswith("upconfirm:"):
            return None
        pending = state.get("update") if state.get("mode") == "update" else None
        if not pending or action != "upconfirm:" + pending["token"]:
            return state, [text("Cette mise à jour a expiré. Utilise le dernier résumé reçu.")], None
        row = self.store.get_agreement(sender, state["agreement_id"])
        if row is None or Draft.of(row).model_dump(mode="json") != state["before"]:
            return (
                {},
                [text("L’accord a changé entre-temps. Recommence avec « Mettre à jour ». Rien n’a été modifié.")],
                None,
            )
        before, after = Draft.model_validate(state["before"]), Draft.model_validate(pending["after"])
        operation = {
            "_operation": "agreement_update",
            "id": pending["token"],
            "agreement_id": row["id"],
            "before": state["before"],
            "after": pending["after"],
        }
        updated = {**row, **pending["after"]}
        share = None
        message = update_message(updated, row["reference"], before, after)
        if message:
            made_on = datetime.fromtimestamp(row["created_at"], ZoneInfo("Africa/Ouagadougou")).date()
            share = send_to_client_button(
                updated,
                row["reference"],
                made_on,
                message=message,
                intro="📤 Préviens ton client : le message est déjà écrit, il te reste à appuyer sur Envoyer.",
            )
        return (
            {},
            [text(f"✅ Accord mis à jour · {row['reference']}")]
            + ([share] if share else [])
            + [buttons("Que souhaites-tu faire ?", [("detail:" + row["id"], "Voir l’accord"), ("list:0", "Mes accords")])],
            operation,
        )

    async def _update_from(self, body, state, replies, sender, message_id=None):
        """Vocal ou message décrivant ce qui a changé -> aperçu « avant → après » à confirmer."""
        if state.get("language") == "moore":
            try:
                body = await translate_all(self.burkimbia, body, "moore", "french")
                if message_id:
                    self.store.record_media(
                        message_id, metadata={"translation_french": body, "status": "translated"}
                    )
            except (MediaError, ValueError, httpx.HTTPError) as error:
                message = str(error) if isinstance(error, MediaError) else "La traduction n’a pas abouti."
                return state, replies + [text(message + " Rien n’a été modifié.")], None
        before = Draft.model_validate(state["before"])
        # Plusieurs vocaux à la suite s’additionnent jusqu’à la confirmation.
        current = Draft.model_validate(state["update"]["after"]) if state.get("update") else before
        try:
            after = await merge_update(self.intelligence, body, current, sender)
        except MediaError as error:
            return state, replies + [text(str(error))], None
        except (ValueError, httpx.HTTPError):
            return (
                state,
                replies + [text("Je n’ai pas compris cette mise à jour. Redis ce qui a changé. Rien n’a été modifié.")],
                None,
            )
        if after.question():
            return state, replies + await self._voice("paid_exceeds", state), None
        if (after.paid or 0) < (before.paid or 0):
            return (
                state,
                replies + [text("Une mise à jour ne peut pas diminuer le montant déjà payé. Redis ce qui a changé.")],
                None,
            )
        lines = self._changes(before, after)
        if not lines:
            state.pop("update", None)
            return (
                state,
                replies + [buttons("Je n’ai rien trouvé à changer. Redis ce qui a changé.", [("upcancel", "Annuler")])],
                None,
            )
        token = uuid4().hex
        state["update"] = {"token": token, "after": after.model_dump(mode="json")}
        intro = (await self._voice("review", state))[:-1] if state.get("language") == "moore" else []
        options = [("upconfirm:" + token, "✅ Enregistrer"), ("upcancel", "Annuler")]
        return state, replies + intro + [buttons("\n".join(lines)[:1024], options)], None

    @staticmethod
    def _changes(before, after):
        """Ce qui change, en « avant → après » ; rien d’inchangé n’est affiché."""
        def amount(value):
            return payments.money(value) if value is not None else "—"

        def day(value):
            return value.strftime("%d/%m/%Y") if value else "—"

        name = display_name(after.client, after.client_family_name)
        lines = [f"✏️ *Mise à jour · {name}*"]
        received = (after.paid or 0) - (before.paid or 0)
        if received:
            lines.append(f"💰 Versement reçu : {payments.money(received)}")
        for label, field, show in [
            ("Client", "client", lambda v: v or "—"),
            ("Objet", "product", lambda v: v or "—"),
            ("Prix total", "total", amount),
            ("Payé", "paid", amount),
            ("Date prévue", "due_date", day),
            ("Téléphone", "client_phone", lambda v: "+" + v if v else "—"),
        ]:
            old, new = getattr(before, field), getattr(after, field)
            if old != new:
                lines.append(f"{label} : {show(old)} → {show(new)}")
        if before.balance != after.balance:
            lines.append(f"Reste : {amount(before.balance)} → {amount(after.balance)}")
        if before.installments != after.installments:
            lines += ["📅 Nouvelles échéances"] + after.schedule_lines()
        if before.key_points != after.key_points and len(lines) == 1:
            lines.append("📝 " + (after.key_points or "Note retirée"))
        return lines if len(lines) > 1 else []

    async def _voice(self, key, state=None):
        """Consigne du parcours, en texte dans les deux langues (plus de vocal préenregistré)."""
        return [text(PROMPTS[key][0])]

    async def _set_client(self, state, message, name, phone, prefer_name=False):
        """Rapproche nom et numéro du brouillon ; la question client n’est plus reposée."""
        update = {}
        if phone:
            update["client_phone"] = phone
        # Un nom écrit en réponse corrige le récit ; celui d’une fiche contact ne le remplace pas.
        if name and (prefer_name or not state["draft"].get("client")):
            update["client"] = name
        draft = Draft.model_validate({**state["draft"], **update})
        state["draft"] = draft.model_dump(mode="json")
        state.pop("asking", None)
        state["skipped"] = sorted({*state.get("skipped", []), "client"})
        return await self._next(draft, state, [], message)

    async def _next(self, draft, state, replies, message):
        """Même parcours dans les deux langues : une seule question client, puis le résumé court.

        En mooré, consignes vocales préenregistrées ; en français, les mêmes phrases en texte.
        """
        state.pop("confirmation", None)
        state.pop("asking", None)
        if draft.question():
            exceeds = draft.paid is not None and draft.total is not None and draft.paid > draft.total
            return state, replies + await self._voice("paid_exceeds" if exceeds else "retry", state), None
        field = missing_field(draft, state.get("skipped", []))
        if field:
            state["asking"] = field
            voice = await self._voice(FIELD_PROMPTS[field], state)
            return (
                state,
                replies
                + voice[:-1]
                + [buttons(voice[-1]["text"]["body"], [(f"skip:{field}", "Passer"), ("new", "Recommencer")])],
                None,
            )
        token = uuid4().hex
        state["confirmation"] = token
        summary = self._short_summary(draft)
        if state.get("language") == "moore":
            # Pas de synthèse vocale mooré pour l’instant : consigne préenregistrée + résumé écrit.
            intro = (await self._voice("review", state))[:-1]
            options = [(f"confirm:{token}", "✅ Enregistrer"), ("new", "🔁 Recommencer")]
        else:
            intro = []
            summary += "\n\nCorrige par message si besoin."
            # Lecture française (Gemini) seulement à la demande.
            options = [(f"confirm:{token}", "✅ Enregistrer"), ("new", "🔁 Recommencer"),
                       (f"read:{token}", "🔊 Écouter")]
        return state, replies + intro + [buttons(summary[:1024], options)], None

    @staticmethod
    def _short_summary(draft):
        """Résumé à vérifier : ce qui a été compris, sans afficher les champs inconnus."""
        lines = [" · ".join(v for v in (draft.client, draft.product) if v) or "Accord"]
        if draft.key_points:
            lines.append("📝 " + draft.key_points)
        amounts = money_line(draft.total, draft.paid, draft.balance)
        if amounts:
            lines.append(amounts)
        if draft.installments:
            lines.append("📅 Échéances")
            lines.extend(draft.schedule_lines())
        elif draft.due_date:
            lines.append("📅 " + draft.due_date.strftime("%d/%m/%Y"))
        if draft.client_phone:
            lines.append("📞 +" + draft.client_phone)
        return "\n".join(lines)

    async def _summary_audio(self, message, state, draft):
        source = spoken_summary(draft)
        language = state.get("language", "french")
        if language == "moore":
            spoken = await moore_spoken_summary(self.burkimbia, draft)
            parts = [await self.burkimbia.synthesize(part, language="moore") for part in pieces(spoken)]
            audio = await join_voice_parts(parts)
            provider = "burkimbia"
        else:
            spoken = source
            audio = await self.intelligence.synthesize_french(spoken)
            provider = "gemini"
        metadata = await archive_audio(self.media, message.get("id") or uuid4().hex, audio[0], audio[2])
        metadata.update(
            {
                "purpose": "agreement_summary",
                "provider": provider,
                "language": language,
                "source_text": source,
                "spoken_text": spoken,
                "confirmation": state.get("confirmation"),
            }
        )
        media_id = await self.whatsapp.upload_audio(*audio)
        return {"type": "audio", "audio": {"id": media_id}, "_local_audio": metadata}

    @staticmethod
    def _language_menu(state):
        token = state["language_choice"]
        return buttons(
            "*Nouvel accord*\nDans quelle langue souhaites-tu décrire ta vente ?",
            [(f"language:french:{token}", "Français"), (f"language:moore:{token}", "Mooré")],
        )

    async def _read_summary(self, sender, message, state, action):
        token = state.get("confirmation")
        if state.get("mode") != "draft" or not token or action != "read:" + token:
            return (
                state,
                [text("Ce résumé a expiré. Utilise le bouton du dernier résumé reçu.")],
                None,
            )
        try:
            draft = Draft.model_validate(state.get("draft", {}))
            reply = await self._summary_audio(message, state, draft)
            if state.get("language") == "moore":
                return state, [reply], None
            return (
                state,
                [
                    reply,
                    text(
                        "🔊 Résumé à vérifier. L’écoute ne valide pas l’accord. "
                        "Corrige par message ou utilise Enregistrer sur le dernier résumé."
                    ),
                ],
                None,
            )
        except (MediaError, ValueError, httpx.HTTPError, OSError, TimeoutError) as error:
            return (
                state,
                [
                    text(
                        str(error)
                        if isinstance(error, MediaError)
                        else "La lecture audio est momentanément indisponible. Le résumé écrit reste à vérifier. "
                        "Aucun accord enregistré."
                    )
                ],
                None,
            )
