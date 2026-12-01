"""Saisie et mise à jour d’accords depuis l’application : même moteur que WhatsApp."""

from urllib.parse import unquote
from uuid import uuid4

import pytest

from bot_wumtaaba.domain import Draft
from test_payments_mobile import IDENTIFIER, OTHER, OWNER, api, session  # noqa: F401


class FakeIntelligence:
    async def transcribe(self, data, filename, mime):
        return "Moussa a pris une moto"

    def __init__(self):
        self.draft = {}
        self.update = ({}, None)
        self.fail = None

    async def extract(self, body, current):
        if self.fail:
            raise self.fail
        return Draft.model_validate({**current, **self.draft})

    async def extract_update(self, body, current):
        data, payment = self.update
        return Draft.model_validate({**current, **data}), payment


@pytest.fixture
def app_api(api):  # noqa: F811
    client, store = api
    fake = FakeIntelligence()
    client.app.state.intelligence = fake
    headers, _ = session(client, store)
    return client, store, headers, fake


def test_draft_from_text_finds_local_phone_and_saves_nothing(app_api):
    client, store, headers, fake = app_api
    fake.draft = {"client": "Moussa", "product": "Moto", "total": 300000, "paid": 100000}
    response = client.post("/mobile/v1/drafts", headers=headers,
                           json={"text": "Moussa, moto 300 000, avance 100 000, numéro 70 11 22 33"})
    assert response.status_code == 200
    body = response.json()
    assert body["draft"]["client_phone"] == "22670112233"
    assert body["balance"] == 200000 and body["missing"] == ["due_date"]
    count = store.db.execute("SELECT COUNT(*) FROM agreements WHERE sender=%s", (OWNER,)).fetchone()[0]
    assert count == 1  # seulement l’accord de la fixture


def test_draft_model_failure_is_reported_without_crash(app_api):
    client, _, headers, fake = app_api
    fake.fail = ValueError("json")
    response = client.post("/mobile/v1/drafts", headers=headers, json={"text": "bla"})
    assert response.status_code == 502


def test_create_is_idempotent_ledgered_and_returns_client_message(app_api):
    client, store, headers, _ = app_api
    identifier = uuid4().hex
    payload = {"id": identifier, "draft": {"client": "Moussa", "client_phone": "70112233", "product": "Moto",
                                           "total": 300000, "paid": 100000, "due_date": "2099-03-01"}}
    first = client.post("/mobile/v1/agreements", headers=headers, json=payload)
    assert first.status_code == 201
    body = first.json()
    assert body["agreement"]["reference"] == "WT-" + identifier[:8].upper()
    assert body["agreement"]["balance"] == 200000
    assert body["agreement"]["payments"][0]["kind"] == "initial"
    assert body["share"]["url"].startswith("https://wa.me/22670112233?text=")
    assert "Bonjour Moussa" in unquote(body["share"]["url"]) and "Bonjour Moussa" in body["share"]["message"]
    # Rejeu après une coupure réseau : pas de doublon.
    again = client.post("/mobile/v1/agreements", headers=headers, json=payload)
    assert again.status_code == 200
    assert store.db.execute("SELECT COUNT(*) FROM agreements WHERE id=%s", (identifier,)).fetchone()[0] == 1
    assert store.db.execute("SELECT COUNT(*) FROM payments WHERE agreement_id=%s", (identifier,)).fetchone()[0] == 1
    # Visible comme un accord WhatsApp (même carnet, même rappel au calendrier).
    assert store.get_agreement(OWNER, "WT-" + identifier[:8].upper())["client"] == "Moussa"
    assert store.db.execute("SELECT COUNT(*) FROM calendar_events WHERE agreement_id=%s",
                            (identifier,)).fetchone()[0] == 1
    channel = store.db.execute("SELECT details FROM audit_events WHERE kind='agreement_created' AND entity_id=%s",
                               (identifier,)).fetchone()[0]
    assert '"mobile"' in channel
    # Un autre commerçant ne peut pas réutiliser l’identifiant.
    foreign, _ = session(client, store, OTHER)
    assert client.post("/mobile/v1/agreements", headers=foreign, json=payload).status_code == 409


@pytest.mark.parametrize("draft,status", [
    ({"client": "A", "total": 1000, "paid": 5000}, 422),  # avance > prix
    ({}, 422),  # rien à retenir
    ({"client": "A", "client_phone": "123"}, 422),  # numéro illisible
    ({"client": "A", "due_date": "01/02/2099"}, 422),
])
def test_create_rejects_invalid_drafts(app_api, draft, status):
    client, _, headers, _ = app_api
    response = client.post("/mobile/v1/agreements", headers=headers, json={"id": uuid4().hex, "draft": draft})
    assert response.status_code == status


def test_update_preview_then_confirm_records_payment_and_client_message(app_api):
    client, store, headers, fake = app_api
    fake.update = ({}, 20000)
    preview = client.post(f"/mobile/v1/agreements/{IDENTIFIER}/preview", headers=headers,
                          json={"text": "Awa a payé 20 000 ce matin"})
    assert preview.status_code == 200
    body = preview.json()
    assert body["payment"] == 20000 and body["after"]["paid"] == 30000 and body["balance"] == 45000
    assert any("Versement reçu" in line for line in body["changes"])
    assert store.get_agreement(OWNER, IDENTIFIER)["paid"] == 10000  # aperçu seulement
    operation = {"id": uuid4().hex, "before": body["before"], "after": body["after"]}
    saved = client.post(f"/mobile/v1/agreements/{IDENTIFIER}/updates", headers=headers, json=operation)
    assert saved.status_code == 200
    result = saved.json()
    assert result["agreement"]["paid"] == 30000
    assert [p["amount"] for p in result["agreement"]["payments"]] == [10000, 20000]
    assert "J’ai bien reçu votre paiement" in result["share"]["message"]
    assert result["share"]["url"].startswith("https://wa.me/22670000009")
    # Rejeu identique : déjà appliqué, pas de second versement.
    again = client.post(f"/mobile/v1/agreements/{IDENTIFIER}/updates", headers=headers, json=operation)
    assert again.status_code == 200 and len(again.json()["agreement"]["payments"]) == 2
    # Ancien aperçu sur un accord qui a changé : refusé.
    stale = {**operation, "id": uuid4().hex, "after": {**body["after"], "paid": 40000}}
    assert client.post(f"/mobile/v1/agreements/{IDENTIFIER}/updates", headers=headers,
                       json=stale).status_code == 409


def test_update_cannot_lower_paid_or_touch_foreign_agreement(app_api):
    client, store, headers, fake = app_api
    before = Draft.of(store.get_agreement(OWNER, IDENTIFIER)).model_dump(mode="json")
    lower = {"id": uuid4().hex, "before": before, "after": {**before, "paid": 0}}
    assert client.post(f"/mobile/v1/agreements/{IDENTIFIER}/updates", headers=headers,
                       json=lower).status_code == 422
    fake.update = ({"paid": 0}, None)
    assert client.post(f"/mobile/v1/agreements/{IDENTIFIER}/preview", headers=headers,
                       json={"text": "il n’a rien payé"}).status_code == 422
    foreign, _ = session(client, store, OTHER)
    assert client.post(f"/mobile/v1/agreements/{IDENTIFIER}/preview", headers=foreign,
                       json={"text": "payé"}).status_code == 404
    edit = {"id": uuid4().hex, "before": before, "after": {**before, "product": "Mil"}}
    assert client.post(f"/mobile/v1/agreements/{IDENTIFIER}/updates", headers=foreign,
                       json=edit).status_code == 404
    assert store.get_agreement(OWNER, IDENTIFIER)["product"] == "Riz"


def test_direct_field_edit_without_ai_updates_due_date(app_api):
    client, store, headers, _ = app_api
    # La fiche fournit l’état exact à renvoyer comme « avant ».
    before = client.get(f"/mobile/v1/agreements/{IDENTIFIER}", headers=headers).json()["draft"]
    edit = {"id": uuid4().hex, "before": before, "after": {**before, "due_date": "2099-12-31"}}
    saved = client.post(f"/mobile/v1/agreements/{IDENTIFIER}/updates", headers=headers, json=edit)
    assert saved.status_code == 200
    assert saved.json()["agreement"]["due_date"] == "2099-12-31"
    assert "Voici notre accord mis à jour" in saved.json()["share"]["message"]


class FakeBurkimbia:
    async def transcribe(self, data, filename, mime, language="moore"):
        return "Moussa da moto"

    async def translate(self, value, source, target):
        return "Moussa a acheté une moto"


class FakeMedia:
    def __init__(self):
        self.saved = []

    async def put(self, name, data, mime):
        self.saved.append((name, len(data), mime))


def test_app_voice_is_transcribed_archived_and_saves_nothing(app_api):
    client, store, headers, _ = app_api
    client.app.state.burkimbia = FakeBurkimbia()
    client.app.state.media = media = FakeMedia()
    audio = b"RIFF" + b"\0" * 4000
    wav = {**headers, "Content-Type": "audio/wav"}
    moore = client.post("/mobile/v1/transcriptions?language=moore", headers=wav, content=audio)
    assert moore.status_code == 200
    assert moore.json() == {"text": "Moussa a acheté une moto", "transcript": "Moussa da moto", "language": "moore"}
    french = client.post("/mobile/v1/transcriptions?language=french", headers=wav, content=audio)
    assert french.json()["text"] == "Moussa a pris une moto"
    assert len(media.saved) == 2 and media.saved[0][2] == "audio/wav"
    kinds = [r[0] for r in store.db.execute("SELECT kind FROM audit_events WHERE kind='mobile_audio_transcribed'")]
    assert len(kinds) == 2
    assert store.db.execute("SELECT COUNT(*) FROM agreements").fetchone()[0] == 1


def test_app_voice_rejects_bad_input_and_keeps_working_without_archive(app_api):
    client, _, headers, _ = app_api
    client.app.state.burkimbia = FakeBurkimbia()
    client.app.state.media = None  # archive indisponible : la saisie continue
    wav = {**headers, "Content-Type": "audio/wav"}
    assert client.post("/mobile/v1/transcriptions?language=french", headers=wav,
                       content=b"x" * 2000).status_code == 200
    assert client.post("/mobile/v1/transcriptions?language=wolof", headers=wav, content=b"x" * 2000).status_code == 422
    assert client.post("/mobile/v1/transcriptions?language=french", headers={**headers, "Content-Type": "text/plain"},
                       content=b"x" * 2000).status_code == 415
    assert client.post("/mobile/v1/transcriptions?language=french", headers=wav, content=b"x").status_code == 422
    assert client.post("/mobile/v1/transcriptions?language=french", headers=wav,
                       content=b"x" * (7 * 1024 * 1024 + 1)).status_code == 413
    assert client.post("/mobile/v1/transcriptions?language=french",
                       headers={"Content-Type": "audio/wav"}, content=b"x" * 2000).status_code == 401
