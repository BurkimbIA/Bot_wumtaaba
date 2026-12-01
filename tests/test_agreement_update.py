"""Mise à jour d’un accord enregistré : vocal ou texte, aperçu, confirmation, message au client."""

import json
from unittest.mock import AsyncMock
from urllib.parse import unquote

import pytest

from bot_wumtaaba.client_copy import update_copy
from bot_wumtaaba.config import Settings
from bot_wumtaaba.conversation import Conversation
from bot_wumtaaba.domain import Draft

OWNER = "22670000001"
IDENTIFIER = "abcd1234aaaa"
BASE = dict(client="Awa", client_phone="22670000009", product="Riz", total=75000, paid=10000,
            due_date="2099-12-20")


def message(body):
    return {"type": "text", "text": {"body": body}}


def button(action):
    return {"type": "interactive", "interactive": {"button_reply": {"id": action}}}


def commit(store, operation, mid):
    store.enqueue(mid, OWNER, message("confirmer"))
    store.claim_inbox()
    store.finish_inbox(mid, OWNER, {}, [message("ok")], operation)


def ids(replies):
    return [
        b["reply"]["id"]
        for r in replies
        if r.get("type") == "interactive" and r["interactive"].get("type") == "button"
        for b in r["interactive"]["action"]["buttons"]
    ]


def bodies(replies):
    return "\n".join(
        r.get("text", {}).get("body") or r.get("interactive", {}).get("body", {}).get("text", "")
        for r in replies
    )


def client_message(replies):
    cta = [r for r in replies if r.get("interactive", {}).get("type") == "cta_url"]
    return unquote(cta[0]["interactive"]["action"]["parameters"]["url"].split("?text=", 1)[1]) if cta else None


@pytest.fixture
def setup(make_store, media):
    store = make_store()
    commit(store, {"id": IDENTIFIER, **BASE, "language": "french"}, "create")
    wa, ai, bia = AsyncMock(), AsyncMock(), AsyncMock()
    wa.upload_audio.return_value = "987654"
    wa.audio.return_value = (b"voice", "voice.ogg", "audio/ogg")
    bot = Conversation(Settings(public_access=True), wa, ai, store, media, bia)
    yield bot, store, ai, bia, wa
    store.close()


async def start(bot):
    fiche_state, fiche, _ = await bot.handle(OWNER, button("detail:" + IDENTIFIER), {})
    assert "update:" + IDENTIFIER in ids(fiche) and not any(i.startswith("history:") for i in ids(fiche))
    state, replies, op = await bot.handle(OWNER, button("update:" + IDENTIFIER), fiche_state)
    assert op is None and state["mode"] == "update" and "Dis ce qui a changé" in bodies(replies)
    return state


async def test_payment_by_text_updates_ledger_and_prepares_client_message(setup):
    bot, store, ai, *_ = setup
    ai.extract_update.return_value = (Draft(**BASE), 20000)
    state = await start(bot)
    state, preview, op = await bot.handle(OWNER, message("Awa m'a donné 20 000 aujourd'hui"), state)
    text = bodies(preview)
    assert op is None and "Versement reçu : 20 000 F CFA" in text
    assert "Payé : 10 000 F CFA → 30 000 F CFA" in text and "Reste : 65 000 F CFA → 45 000 F CFA" in text
    confirm = next(i for i in ids(preview) if i.startswith("upconfirm:"))
    assert store.get_agreement(OWNER, IDENTIFIER)["paid"] == 10000  # rien d’écrit avant confirmation
    state, saved, op = await bot.handle(OWNER, button(confirm), state)
    assert state == {} and op["_operation"] == "agreement_update"
    copy = client_message(saved)
    assert "J’ai bien reçu votre paiement de 20 000 F CFA" in copy and "Il reste 45 000 F CFA" in copy
    commit(store, op, "confirm-1")
    row = store.get_agreement(OWNER, IDENTIFIER)
    assert (row["paid"], row["balance"]) == (30000, 45000)
    assert [p["amount"] for p in store.payment_history(OWNER, IDENTIFIER)] == [10000, 20000]
    audit = store.db.execute(
        "SELECT details FROM audit_events WHERE kind='agreement_updated' AND entity_id=%s", (IDENTIFIER,)
    ).fetchone()
    assert json.loads(audit[0])["before"]["paid"] == 10000
    # Un double appui ne repasse pas : l’état a été vidé.
    _, again, op = await bot.handle(OWNER, button(confirm), {})
    assert op is None and "expiré" in bodies(again)


async def test_full_payment_settles_agreement_and_cancels_reminders(setup):
    bot, store, ai, *_ = setup
    ai.extract_update.return_value = (Draft(**BASE), 65000)
    state = await start(bot)
    state, preview, _ = await bot.handle(OWNER, message("il a fini de payer"), state)
    _, saved, op = await bot.handle(OWNER, button(next(i for i in ids(preview) if i.startswith("upconfirm:"))), state)
    assert "Tout est réglé" in client_message(saved)
    commit(store, op, "confirm-settle")
    assert store.get_agreement(OWNER, IDENTIFIER)["balance"] == 0
    statuses = {r[0] for r in store.db.execute("SELECT status FROM reminders WHERE event_id=%s", (IDENTIFIER,))}
    assert statuses <= {"cancelled"}
    event = store.db.execute("SELECT status FROM calendar_events WHERE agreement_id=%s", (IDENTIFIER,)).fetchone()
    assert event[0] == "settled"


async def test_new_date_moves_calendar_and_reminders(setup):
    bot, store, ai, *_ = setup
    ai.extract_update.return_value = (Draft(**{**BASE, "due_date": "2099-12-31"}), None)
    state = await start(bot)
    state, preview, _ = await bot.handle(OWNER, message("elle paiera le 31 décembre"), state)
    assert "Date prévue : 20/12/2099 → 31/12/2099" in bodies(preview)
    _, saved, op = await bot.handle(OWNER, button(next(i for i in ids(preview) if i.startswith("upconfirm:"))), state)
    copy = client_message(saved)
    assert "Voici notre accord mis à jour" in copy and "31/12/2099" in copy and "paiement de" not in copy
    old = {r[0] for r in store.db.execute("SELECT scheduled_at FROM reminders WHERE event_id=%s", (IDENTIFIER,))}
    commit(store, op, "confirm-date")
    new = {r[0] for r in store.db.execute("SELECT scheduled_at FROM reminders WHERE event_id=%s", (IDENTIFIER,))}
    assert old and new and old.isdisjoint(new)
    assert store.get_agreement(OWNER, IDENTIFIER)["due_date"] == "2099-12-31"


async def test_stale_preview_never_overwrites_a_newer_payment(setup):
    bot, store, ai, *_ = setup
    ai.extract_update.return_value = (Draft(**BASE), 5000)
    state = await start(bot)
    state, preview, _ = await bot.handle(OWNER, message("5000 reçus"), state)
    commit(store, {"_operation": "payment", "id": "other", "agreement_id": IDENTIFIER,
                   "amount": 1000, "expected_paid": 10000}, "other-payment")
    _, replies, op = await bot.handle(OWNER, button(next(i for i in ids(preview) if i.startswith("upconfirm:"))), state)
    assert op is None and "a changé" in bodies(replies)
    assert store.get_agreement(OWNER, IDENTIFIER)["paid"] == 11000


async def test_lower_paid_or_nothing_new_is_not_saved(setup):
    bot, store, ai, *_ = setup
    state = await start(bot)
    ai.extract_update.return_value = (Draft(**{**BASE, "paid": 5000}), None)
    state, replies, op = await bot.handle(OWNER, message("en fait il avait payé 5000"), state)
    assert op is None and "ne peut pas diminuer" in bodies(replies)
    ai.extract_update.return_value = (Draft(**BASE), None)
    state, replies, op = await bot.handle(OWNER, message("rien"), state)
    assert op is None and "rien trouvé" in bodies(replies) and state["mode"] == "update"
    state, replies, op = await bot.handle(OWNER, button("upcancel"), state)
    assert state == {} and op is None and "Rien n’a été modifié" in bodies(replies)


async def test_moore_update_by_voice_uses_moore_models(setup, make_store):
    bot, store, ai, bia, wa = setup
    commit(store, {"id": "moore12345678", **BASE, "language": "moore"}, "create-moore")
    bia.transcribe.return_value = "mooré"
    bia.translate.return_value = "Awa a donné 10 000."
    ai.extract_update.return_value = (Draft(**BASE), 10000)
    state, _, _ = await bot.handle(OWNER, button("update:moore12345678"), {})
    assert state["language"] == "moore"
    state, preview, op = await bot.handle(
        OWNER, {"id": "wamid.update", "type": "audio", "audio": {"id": "123"}}, state
    )
    bia.transcribe.assert_awaited_once()
    assert ai.extract_update.await_args.args[0] == "Awa a donné 10 000."
    assert all(r["type"] != "audio" for r in preview) and "Versement reçu : 10 000 F CFA" in bodies(preview)
    assert "Transcription" not in bodies(preview)


async def test_new_local_number_replaces_the_old_one(setup):
    bot, store, ai, *_ = setup
    ai.extract_update.return_value = (Draft(**{**BASE, "client_phone": None}), None)
    state = await start(bot)
    state, preview, _ = await bot.handle(OWNER, message("Son numéro c'est le 76 55 44 33."), state)
    assert "Téléphone : +22670000009 → +22676554433" in bodies(preview)


def test_update_copy_texts():
    data = {**BASE, "paid": 30000}
    assert "Il reste 45 000 F CFA" in update_copy(data, "WT-1", 20000, False)
    assert "Voici notre accord mis à jour" not in update_copy(data, "WT-1", 20000, False)
    settled = update_copy({**BASE, "paid": 75000}, "WT-1", 65000, True)
    assert "Tout est réglé" in settled and "mis à jour" not in settled
    assert "Prix total : 80 000 F CFA" in update_copy({**BASE, "total": 80000}, "WT-1", None, True)
