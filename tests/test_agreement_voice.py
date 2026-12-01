import base64
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from bot_wumtaaba.agreement_voice import pieces, spoken_summary, verify_spoken_amounts
from bot_wumtaaba.clients import Intelligence, MediaError
from bot_wumtaaba.config import Settings
from bot_wumtaaba.conversation import Conversation
from bot_wumtaaba.domain import Draft


def msg(body):
    return {"type": "text", "text": {"body": body}}


def click(action):
    return {"type": "interactive", "interactive": {"button_reply": {"id": action}}}


@pytest.fixture
def setup(make_store, media):
    settings = Settings(public_access=True)
    store = make_store()
    wa, ai, bia = AsyncMock(), AsyncMock(), AsyncMock()
    draft = Draft(client="Awa", product="Riz", total=30000, paid=10000, due_date="2026-12-20")
    ai.extract.return_value = draft
    ai.transcribe.return_value = "Awa achète du riz pour 30000 francs."
    ai.synthesize_french.return_value = (b"french audio", "fr.mp3", "audio/mpeg")
    bia.transcribe.return_value = "Texte mooré issu du vocal"
    bia.translate.return_value = "Awa achète du riz pour 30000 francs, avance 10000."
    bia.synthesize.return_value = (b"moore audio", "mo.mp3", "audio/mpeg")
    wa.audio.return_value = (b"voice", "voice.ogg", "audio/ogg")
    wa.upload_audio.return_value = "987654"
    yield SimpleNamespace(
        bot=Conversation(settings, wa, ai, store, media, bia),
        store=store,
        wa=wa,
        ai=ai,
        bia=bia,
        draft=draft,
    )
    store.close()


async def begin(s, language="moore"):
    state, replies, op = await s.bot.handle("owner", click("new"), {})
    assert op is None and "Français" in str(replies) and "Mooré" in str(replies)
    return (
        await s.bot.handle(
            "owner", click(f"language:{language}:" + state["language_choice"]), state
        )
    )[0]


async def summary(s, language="moore"):
    state = await begin(s, language)
    state = (await s.bot.handle("owner", msg("Description de la vente"), state))[0]
    if state.get("asking") == "client":
        # En mooré, le nom et le numéro manquants sont demandés en une fois avant le résumé.
        state = (await s.bot.handle("owner", msg("+22670123456"), state))[0]
    return state


async def test_language_choice_required_before_any_processing_and_old_buttons_expire(setup):
    s = setup
    state, _, _ = await s.bot.handle("owner", click("new"), {})
    old = state["language_choice"]
    state, _, _ = await s.bot.handle("owner", {"type": "audio", "audio": {"id": "123"}}, state)
    assert "pending_audio" not in state
    s.wa.audio.assert_not_called()
    s.ai.extract.assert_not_called()
    s.bia.transcribe.assert_not_called()
    state, _, _ = await s.bot.handle("owner", msg("mooré"), state)
    assert state["language"] == "moore"
    state, replies, _ = await s.bot.handle("owner", click("language:french:" + old), state)
    assert state["language"] == "moore" and "expiré" in str(replies)


async def test_moore_audio_direct_transcription_translation_and_extraction(setup):
    s = setup
    state = await begin(s)
    state, replies, op = await s.bot.handle(
        "owner", {"id": "original", "type": "audio", "audio": {"id": "123"}}, state
    )
    s.wa.audio.assert_awaited_once_with("123")
    assert "pending_audio" not in state
    assert "autorises-tu" not in str(replies) and "Accepter" not in str(replies)
    s.bia.transcribe.assert_awaited_once_with(b"voice", "voice.ogg", "audio/ogg", language="moore")
    s.bia.translate.assert_awaited_once_with(
        "Texte mooré issu du vocal", source="moore", target="french"
    )
    s.ai.transcribe.assert_not_called()
    s.ai.extract.assert_awaited_once_with(s.bia.translate.return_value, {})
    # La transcription et la traduction ne sont plus montrées en mooré.
    assert "Texte mooré issu du vocal" not in str(replies) and "Traduction" not in str(replies)
    assert all(r["type"] != "audio" for r in replies) and state["asking"] == "client"
    assert "skip:client" in str(replies) and "confirmation" not in state
    state, replies, op = await s.bot.handle("owner", msg("+226 70 12 34 56"), state)
    assert state["confirmation"] and op is None and s.store.list_agreements("owner") == []
    assert "✅ Enregistrer" in str(replies)
    state, _, op = await s.bot.handle("owner", click("confirm:" + state["confirmation"]), state)
    assert op["language"] == "moore" and op["total"] == 30000 and state == {}


@pytest.mark.parametrize("action", ["audio:legacy", "refuse:legacy"])
async def test_legacy_audio_buttons_expire_without_processing(setup, action):
    s = setup
    state = await begin(s)
    state["pending_audio"] = {
        "id": "123",
        "token": "legacy",
        "message_id": "original",
        "language": "moore",
    }
    _, replies, op = await s.bot.handle("owner", click(action), state)
    s.wa.audio.assert_not_called()
    s.bia.transcribe.assert_not_called()
    s.ai.extract.assert_not_called()
    assert op is None and "expiré" in str(replies)


async def test_french_voice_uses_gemini_without_translation(setup):
    s = setup
    state = await begin(s, "french")
    state, replies, op = await s.bot.handle(
        "owner", {"type": "audio", "audio": {"id": "123"}}, state
    )
    s.wa.audio.assert_awaited_once_with("123")
    assert "pending_audio" not in state and "autorises-tu" not in str(replies)
    s.ai.transcribe.assert_awaited_once()
    s.bia.transcribe.assert_not_called()
    s.bia.translate.assert_not_called()
    # Même parcours qu’en mooré : transcription interne, question client en texte.
    assert op is None and state["asking"] == "client" and "Transcription" not in str(replies)
    assert "Quel nom veux-tu noter" in str(replies) and not any(r["type"] == "audio" for r in replies)


async def test_translation_failure_preserves_original_and_prevents_extraction(setup):
    s = setup
    state = await begin(s)
    s.bia.translate.side_effect = MediaError("Traduction indisponible")
    state, replies, op = await s.bot.handle(
        "owner", {"type": "audio", "audio": {"id": "123"}}, state
    )
    assert "Texte mooré issu du vocal" not in str(replies) and "indisponible" in str(replies)
    assert "confirmation" not in state and op is None
    s.ai.extract.assert_not_called()


async def test_moore_text_and_correction_failure_invalidate_previous_summary(setup):
    s = setup
    state = await summary(s)
    old = state["confirmation"]
    s.bia.translate.side_effect = MediaError("Erreur traduction")
    state, _, op = await s.bot.handle("owner", msg("Correction en mooré"), state)
    assert op is None and "confirmation" not in state
    _, replies, op = await s.bot.handle("owner", click("confirm:" + old), state)
    assert op is None and "expiré" in str(replies)


async def test_moore_complete_draft_shows_text_review_without_synthesis(setup):
    s = setup
    s.ai.extract.return_value = s.draft.model_copy(update={"client_phone": "22670123456"})
    state = await begin(s)
    state, replies, op = await s.bot.handle("owner", msg("Description"), state)
    assert op is None and state["confirmation"]
    assert all(r["type"] != "audio" for r in replies) and "_local_audio" not in str(replies)
    s.bia.synthesize.assert_not_called()
    s.ai.synthesize_french.assert_not_called()
    body = replies[-1]["interactive"]["body"]["text"]
    assert "reste 20 000 F" in body and "Client :" not in body
    titles = [b["reply"]["title"] for b in replies[-1]["interactive"]["action"]["buttons"]]
    assert titles == ["✅ Enregistrer", "🔁 Recommencer"]
    _, replies, agreement = await s.bot.handle("owner", click("confirm:" + state["confirmation"]), state)
    assert agreement["language"] == "moore" and all(r["type"] != "audio" for r in replies)
    s.bia.synthesize.assert_not_called()


async def test_moore_asks_client_once_for_name_and_phone_together(setup):
    s = setup
    # Récit libre sans client, prix ni date : une seule relance, sur le client.
    s.ai.extract.return_value = Draft(product="riz")
    state = await begin(s)
    state, replies, _ = await s.bot.handle("owner", msg("riz"), state)
    assert state["asking"] == "client" and all(r["type"] != "audio" for r in replies)
    assert "Son nom suffit" in str(replies)
    s.ai.extract.reset_mock()
    state, replies, _ = await s.bot.handle("owner", msg("Moussa Sankara, tel : 70 12 34 56"), state)
    s.ai.extract.assert_not_called()
    assert state["draft"]["client"] == "Moussa Sankara"
    assert state["draft"]["client_phone"] == "22670123456"
    assert state["confirmation"] and "asking" not in state
    assert state["draft"]["total"] is None and state["draft"]["due_date"] is None


async def test_moore_name_only_answer_is_not_asked_again(setup):
    s = setup
    s.ai.extract.return_value = Draft(product="riz")
    state = await begin(s)
    state, _, _ = await s.bot.handle("owner", msg("riz"), state)
    state, _, _ = await s.bot.handle("owner", msg("Awa"), state)
    assert state["draft"]["client"] == "Awa" and state["draft"]["client_phone"] is None
    assert state["confirmation"] and "asking" not in state


async def test_moore_voice_answer_to_client_question_is_not_repeated(setup):
    s = setup
    s.ai.extract.return_value = Draft(product="riz")
    state = await begin(s)
    state, _, _ = await s.bot.handle("owner", msg("riz"), state)
    s.ai.extract.return_value = Draft(product="riz", client="Awa")
    state, _, _ = await s.bot.handle("owner", {"type": "audio", "audio": {"id": "9"}}, state)
    assert "Quel nom veux-tu noter" in s.ai.extract.await_args.args[0]
    assert state["confirmation"] and "asking" not in state


async def test_written_name_corrects_story_name(setup):
    s = setup
    s.ai.extract.return_value = Draft(client="Mousa", product="riz")
    state = await begin(s)
    state, _, _ = await s.bot.handle("owner", msg("riz"), state)
    state, _, _ = await s.bot.handle("owner", msg("Moussa Sankara 70123456"), state)
    assert state["draft"]["client"] == "Moussa Sankara"


@pytest.mark.parametrize("typed", ["56982354", "56 98 23 54", "+226 56 98 23 54", "0022656982354"])
async def test_moore_typed_phone_is_accepted_without_models(setup, typed):
    s = setup
    state = await begin(s)
    state, _, _ = await s.bot.handle("owner", msg("Description"), state)
    assert state["asking"] == "client"
    s.bia.translate.reset_mock()
    s.ai.extract.reset_mock()
    state, _, _ = await s.bot.handle("owner", msg(typed), state)
    assert state["draft"]["client_phone"] == "22656982354" and state["confirmation"]
    # Le numéro n’est jamais traduit ; seul le résumé vocal part du français vers le mooré.
    assert all(c.kwargs.get("source") == "french" for c in s.bia.translate.await_args_list)
    s.ai.extract.assert_not_called()


async def test_moore_invalid_digits_explain_instead_of_repeating(setup):
    s = setup
    state = await begin(s)
    state, _, _ = await s.bot.handle("owner", msg("Description"), state)
    s.ai.extract.reset_mock()
    state, replies, _ = await s.bot.handle("owner", msg("1234"), state)
    assert "Numéro non reconnu" in str(replies) and state["asking"] == "client"
    s.ai.extract.assert_not_called()


async def test_moore_contact_share_fills_phone(setup):
    s = setup
    state = await begin(s)
    state, _, _ = await s.bot.handle("owner", msg("Description"), state)
    contact = {"type": "contacts", "contacts": [{"phones": [{"phone": "+226 70 12 34 56", "wa_id": "22670123456"}]}]}
    state, _, _ = await s.bot.handle("owner", contact, state)
    assert state["draft"]["client_phone"] == "22670123456" and state["confirmation"]


async def test_contact_from_address_book_fills_missing_name_and_local_number(setup):
    s = setup
    s.ai.extract.return_value = Draft(product="riz")
    state = await begin(s)
    state, _, _ = await s.bot.handle("owner", msg("riz"), state)
    assert state["asking"] == "client"
    # Partage possible à tout moment, même pendant la question du nom.
    contact = {"type": "contacts", "contacts": [
        {"name": {"formatted_name": "Awa Ouédraogo"}, "phones": [{"phone": "70 12 34 56"}]}]}
    state, _, _ = await s.bot.handle("owner", contact, state)
    assert state["draft"]["client"] == "Awa Ouédraogo"
    assert state["draft"]["client_phone"] == "22670123456" and state["confirmation"]


async def test_contact_keeps_name_from_story(setup):
    s = setup
    state = await begin(s)
    state, _, _ = await s.bot.handle("owner", msg("Description"), state)
    contact = {"type": "contacts", "contacts": [
        {"name": {"formatted_name": "Awa boutique"}, "phones": [{"phone": "70 12 34 56"}]}]}
    state, _, _ = await s.bot.handle("owner", contact, state)
    assert state["draft"]["client"] == "Awa" and state["draft"]["client_phone"] == "22670123456"


@pytest.mark.parametrize("language", ["french"])
async def test_summary_audio_is_opt_in_and_does_not_save_or_confirm(setup, language):
    s = setup
    state = await summary(s, language)
    s.ai.synthesize_french.assert_not_called()
    s.bia.synthesize.assert_not_called()
    if language == "moore":
        s.bia.translate.return_value = "Libellé mooré"
    state, replies, op = await s.bot.handle("owner", click("read:" + state["confirmation"]), state)
    assert op is None and state["confirmation"]
    assert replies[0]["audio"]["id"] == "987654"
    assert replies[0]["_local_audio"]["purpose"] == "agreement_summary"
    assert replies[0]["_local_audio"]["language"] == language
    assert s.store.list_agreements("owner") == []
    if language == "moore":
        s.bia.synthesize.assert_awaited_once()
        s.ai.synthesize_french.assert_not_called()
    else:
        s.ai.synthesize_french.assert_awaited_once()
        s.bia.synthesize.assert_not_called()
    _, _, agreement = await s.bot.handle("owner", click("confirm:" + state["confirmation"]), state)
    assert agreement["total"] == 30000


async def test_stale_readback_button_and_changed_amounts_never_generate_speech(setup):
    s = setup
    state = await summary(s)
    _, replies, _ = await s.bot.handle("owner", click("read:old"), state)
    assert "expiré" in str(replies)
    s.bia.synthesize.assert_not_called()
    s.wa.upload_audio.reset_mock()
    s.bia.translate.return_value = "Une traduction avec seulement 90000 francs."
    _, replies, op = await s.bot.handle("owner", click("read:" + state["confirmation"]), state)
    assert "intitulés du résumé est invalide" in str(replies) and op is None
    s.bia.synthesize.assert_not_called()
    s.wa.upload_audio.assert_not_called()


async def test_tts_failure_keeps_draft_available_without_saving(setup):
    s = setup
    state = await summary(s, "french")
    s.ai.synthesize_french.side_effect = httpx.ConnectError("private provider detail")
    state, replies, op = await s.bot.handle("owner", click("read:" + state["confirmation"]), state)
    assert state["confirmation"] and op is None
    assert "private provider detail" not in str(replies)
    s.wa.upload_audio.assert_not_called()


def test_split_long_input_without_truncation_and_exact_spoken_fields(setup):
    value = " ".join(["mot"] * 600)
    result = pieces(value)
    assert len(result) > 1 and all(len(part) <= 480 for part in result)
    assert " ".join(result) == value
    body = spoken_summary(setup.draft)
    for item in ["Awa", "Riz", "30000", "10000", "20000", "20/12/2026"]:
        assert item in body
    verify_spoken_amounts("30 000, 10 000 et 20 000", setup.draft)
    with pytest.raises(MediaError):
        verify_spoken_amounts("30000, 1000 et 20000", setup.draft)


async def test_french_tts_decodes_pcm_and_converts_for_whatsapp(monkeypatch):
    from bot_wumtaaba import media

    convert = AsyncMock(return_value=(b"mp3", "fr.mp3", "audio/mpeg"))
    monkeypatch.setattr(media, "encode_whatsapp_audio", convert)

    def handler(request):
        data = json.loads(request.content)
        assert data["generationConfig"]["responseModalities"] == ["AUDIO"]
        assert "30000" in data["contents"][0]["parts"][0]["text"]
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {
                                    "inlineData": {
                                        "data": base64.b64encode(b"\0" * 4800).decode(),
                                        "mimeType": "audio/L16;codec=pcm;rate=24000",
                                    }
                                }
                            ]
                        },
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = Intelligence(Settings(gemini_api_key="test"), http)
        result = await client.synthesize_french("Prix : 30000 francs CFA.")
    assert result[2] == "audio/mpeg" and convert.call_args.args[0].startswith(b"RIFF")


async def test_french_tts_rejects_text_instead_of_audio():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200,
                json={
                    "candidates": [
                        {"finishReason": "STOP", "content": {"parts": [{"text": "no audio"}]}}
                    ]
                },
            )
        )
    ) as http:
        client = Intelligence(Settings(gemini_api_key="test"), http)
        with pytest.raises(MediaError):
            await client.synthesize_french("Résumé à vérifier.")


async def test_moore_readback_protects_numbers_and_date_from_translation(setup):
    from bot_wumtaaba.agreement_voice import moore_spoken_summary

    s = setup

    # Simulate a translator that is unable to handle dates or monetary amounts.
    async def translate(value, source, target):
        assert "30000" not in value and "10000" not in value
        assert "20/12/2026" not in value
        return "libellé mooré"

    s.bia.translate.side_effect = translate
    result = await moore_spoken_summary(s.bia, s.draft)
    for exact in ["Awa", "30000", "10000", "20000", "20/12/2026"]:
        assert exact in result


async def test_partial_moore_voice_asks_missing_fields_instead_of_summary(setup):
    s = setup
    s.ai.extract.return_value = Draft(product="riz", total=30000)
    state = await begin(s, "moore")
    state, replies, op = await s.bot.handle(
        "owner", {"id": "partial-voice", "type": "audio", "audio": {"id": "123"}}, state
    )
    assert op is None and "confirmation" not in state and state["asking"] == "client"
    assert "Son nom suffit" in str(replies) and "Non renseigné" not in str(replies)


async def test_partial_readback_keeps_unknown_amounts_unknown(setup):
    from bot_wumtaaba.agreement_voice import moore_spoken_summary

    draft = Draft(product="riz", total=30000)
    french = spoken_summary(draft)
    assert "Prix total : 30000 francs CFA" in french
    assert "Avance déjà payée : non renseigné" in french
    assert "Reste à payer : non renseigné" in french
    assert "None" not in french
    setup.bia.translate.return_value = "libellé mooré"
    spoken = await moore_spoken_summary(setup.bia, draft)
    assert "30000" in spoken and "None" not in spoken
    verify_spoken_amounts(spoken, draft)


async def test_free_key_points_are_included_in_french_and_moore_readback():
    from bot_wumtaaba.agreement_voice import moore_spoken_summary

    draft = Draft(key_points="Livraison à préciser avec Salif.")
    assert draft.key_points in spoken_summary(draft)
    api = AsyncMock()
    api.translate.side_effect = lambda value, **kwargs: "Mooré : " + value
    spoken = await moore_spoken_summary(api, draft)
    assert "Mooré : " + draft.key_points in spoken


@pytest.mark.parametrize("replacement", ["100000 francs le 20/12/2026", "10000 francs le 01/01/2027", "sans nombres"])
async def test_moore_key_points_reject_changed_or_missing_numbers(replacement):
    from bot_wumtaaba.agreement_voice import moore_spoken_summary

    points = "10000 francs le 20/12/2026"
    api = AsyncMock()
    api.translate.side_effect = lambda value, **kwargs: replacement if value == points else value
    with pytest.raises(MediaError, match="nombres du résumé"):
        await moore_spoken_summary(api, Draft(key_points=points))


async def test_moore_key_points_preserve_numbers_and_dates():
    from bot_wumtaaba.agreement_voice import moore_spoken_summary

    points = "10000 francs le 20/12/2026"
    api = AsyncMock()
    api.translate.side_effect = lambda value, **kwargs: value
    assert points in await moore_spoken_summary(api, Draft(key_points=points))


async def test_french_merchant_can_type_a_french_national_number(setup):
    s = setup
    s.ai.extract.return_value = Draft(product="téléphones")
    state, _, _ = await s.bot.handle("33600000001", click("new"), {})
    state, _, _ = await s.bot.handle("33600000001", click("language:moore:" + state["language_choice"]), state)
    state, _, _ = await s.bot.handle("33600000001", msg("téléphones"), state)
    state, replies, _ = await s.bot.handle("33600000001", msg("Salif Sawadogo 0612345629"), state)
    assert "Numéro non reconnu" not in str(replies)
    assert state["draft"]["client_phone"] == "33612345629" and state["draft"]["client"] == "Salif Sawadogo"


async def test_review_without_amounts_shows_no_question_marks(setup):
    s = setup
    s.ai.extract.return_value = Draft(
        client="Salif", product="téléphones", client_phone="22670123456",
        key_points="Salif prend 10 téléphones, le reste le 13/12. Prix non précisé.",
        installments=[{"due_date": "2026-12-13", "amount": None, "label": "le reste"}],
    )
    state = await begin(s)
    state, replies, _ = await s.bot.handle("owner", msg("vente"), state)
    body = replies[-1]["interactive"]["body"]["text"]
    assert "?" not in body.replace("Prix non précisé.", "")
    assert "📝 Salif prend 10 téléphones" in body and "• 13/12/2026 · le reste" in body
    _, replies, op = await s.bot.handle("owner", click("confirm:" + state["confirmation"]), state)
    # Confirmation mooré courte, en texte, sans consigne de rappel inutile.
    assert all(r["type"] != "audio" for r in replies) and "Aucun rappel" not in str(replies) and op


@pytest.mark.parametrize("language", ["french", "moore"])
async def test_confirmation_offers_copy_to_client_in_both_languages(setup, language):
    s = setup
    state = await summary(s, language)
    _, replies, agreement = await s.bot.handle("owner", click("confirm:" + state["confirmation"]), state)
    share = [r for r in replies if r.get("interactive", {}).get("type") == "cta_url"]
    assert agreement and len(share) == 1
    assert share[0]["interactive"]["action"]["parameters"]["url"].startswith("https://wa.me/22670123456?text=")


async def test_local_phone_written_in_story_is_kept(setup):
    s = setup
    s.ai.extract.return_value = Draft(client="Ali Traoré", total=50000, paid=20000)
    state = await begin(s, "french")
    state, replies, _ = await s.bot.handle(
        "owner", msg("2 sacs de riz à Ali Traoré, 70 12 34 56, pour 50 000 F."), state)
    assert state["draft"]["client_phone"] == "22670123456" and state["confirmation"]
    assert "Quel nom veux-tu noter" not in str(replies)


async def test_moore_choice_sends_short_text_without_welcome_voice(setup):
    s = setup
    state, _, _ = await s.bot.handle("owner", click("new"), {})
    state, replies, op = await s.bot.handle(
        "owner", click("language:moore:" + state["language_choice"]), state
    )
    assert op is None and state["language"] == "moore"
    assert [r["type"] for r in replies] == ["text"] and "Raconte ta vente" in str(replies)
    s.wa.upload_audio.assert_not_awaited()
