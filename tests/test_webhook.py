import asyncio
import hashlib
import hmac
import json
import time
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from bot_wumtaaba.config import Settings
from bot_wumtaaba.main import create_app, process_once


@pytest.fixture
def settings(database):
    return Settings(
        _env_file=None,
        whatsapp_token="test-meta",
        meta_app_secret="test-secret",
        webhook_verify_token="test-verify-token-24-characters",
        gemini_api_key="test-ai",
        whatsapp_phone_number_id="123",
        allowed_senders="22670000000",
        supabase_url="https://project.supabase.co",
        supabase_api_key="test",
        aws_access_key_id="test",
        aws_secret_access_key="test",
        **database,
    )


def payload(sender="22670000000", phone="123", msg_id="message-1", age=0):
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {"phone_number_id": phone},
                            "messages": [
                                {
                                    "id": msg_id,
                                    "from": sender,
                                    "timestamp": str(int(time.time()) - age),
                                    "type": "text",
                                    "text": {"body": "menu"},
                                }
                            ],
                        },
                    }
                ]
            }
        ],
    }


def post(client, data):
    body = json.dumps(data).encode()
    sig = "sha256=" + hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
    return client.post("/webhook", content=body, headers={"x-hub-signature-256": sig})


def test_verification_and_no_public_docs(settings):
    with TestClient(create_app(settings, run_worker=False)) as client:
        home = client.get("/", follow_redirects=False)
        assert home.status_code == 303 and home.headers["location"] == "/admin?view=models"
        assert client.get("/healthz").status_code == 200
        assert client.get("/docs").status_code == 404
        assert client.get("/webhook").status_code == 403
        assert (
            client.get(
                "/webhook",
                params={
                    "hub.mode": "subscribe",
                    "hub.verify_token": settings.webhook_verify_token.get_secret_value(),
                    "hub.challenge": "123456",
                },
            ).text
            == "123456"
        )


def test_unsigned_and_tampered_rejected(settings):
    with TestClient(create_app(settings, run_worker=False)) as client:
        assert client.post("/webhook", json=payload()).status_code == 403
        assert (
            client.post(
                "/webhook", content=b"{}", headers={"x-hub-signature-256": "bad"}
            ).status_code
            == 403
        )
        assert client.app.state.store.claim_inbox() is None


def test_idempotence_and_sender_filter(settings):
    with TestClient(create_app(settings, run_worker=False)) as client:
        assert post(client, payload()).status_code == 200
        post(client, payload())
        post(client, payload(sender="999", msg_id="other"))
        post(client, payload(phone="wrong", msg_id="wrong"))
        post(client, payload(age=86400, msg_id="old"))
        job = client.app.state.store.claim_inbox()
        assert job["id"] == "message-1"
        assert client.app.state.store.claim_inbox() is None


def test_payload_limit_and_malformed(settings):
    with TestClient(create_app(settings, run_worker=False)) as client:
        assert client.post("/webhook", content=b"x" * 1_000_001).status_code == 413
        assert post(client, []).status_code == 400
        assert (
            post(client, {"object": "whatsapp_business_account", "entry": "bad"}).status_code == 400
        )


def test_hourly_limit(settings):
    settings.max_messages_per_hour = 1
    with TestClient(create_app(settings, run_worker=False)) as client:
        post(client, payload(msg_id="one"))
        post(client, payload(msg_id="two"))
        assert client.app.state.store.count_recent("22670000000") == 1


@pytest.mark.asyncio
async def test_worker_transaction_and_send(make_store):
    store = make_store()
    store.enqueue("id", "user", {"type": "text"})
    conversation = AsyncMock()
    conversation.handle.return_value = ({}, [{"type": "text", "text": {"body": "ok"}}], None)
    whatsapp = AsyncMock()
    whatsapp.send.return_value = "remote-id"
    assert await process_once(store, conversation, whatsapp)
    assert not await process_once(store, conversation, whatsapp)
    assert store.db.execute("SELECT status FROM outbox").fetchone()[0] == "sent"
    store.close()


@pytest.mark.asyncio
async def test_ambiguous_send_never_auto_retried(make_store):
    store = make_store()
    store.enqueue("id", "user", {"type": "text"})
    conversation = AsyncMock()
    conversation.handle.return_value = ({}, [{"type": "text", "text": {"body": "ok"}}], None)
    whatsapp = AsyncMock()
    whatsapp.send.side_effect = httpx.ReadTimeout("network")
    await process_once(store, conversation, whatsapp)
    store.recover()
    assert store.claim_outbox() is None
    assert store.db.execute("SELECT status FROM outbox").fetchone()[0] == "uncertain"
    store.close()


@pytest.mark.asyncio
async def test_old_incoming_never_processed_after_restart(make_store):
    store = make_store()
    store.enqueue("old", "user", {"timestamp": str(int(time.time()) - 86400)})
    conversation, whatsapp = AsyncMock(), AsyncMock()
    await process_once(store, conversation, whatsapp)
    conversation.handle.assert_not_awaited()
    assert store.db.execute("SELECT status FROM inbox").fetchone()[0] == "failed"
    store.close()


@pytest.mark.asyncio
async def test_provider_outage_after_three_attempts_notifies_user(make_store):
    store = make_store()
    store.enqueue("failure", "user", {"type": "audio"})
    conversation, whatsapp = AsyncMock(), AsyncMock()
    conversation.handle.side_effect = httpx.ReadTimeout("provider unavailable")
    whatsapp.send.return_value = "error-notice"
    for _ in range(3):
        store.db.execute("UPDATE inbox SET available_at=0")
        await process_once(store, conversation, whatsapp)
    assert whatsapp.send.await_count == 1
    assert "indisponible" in whatsapp.send.call_args.args[1]["text"]["body"]
    store.close()


@pytest.mark.asyncio
async def test_typing_dots_stay_visible_until_the_voice_reply(make_store, monkeypatch):
    import bot_wumtaaba.main as main

    monkeypatch.setattr(main, "TYPING_REFRESH_SECONDS", 0.01)
    store = make_store()
    store.enqueue("voice", "user", {"type": "audio", "id": "wamid.voice"})
    conversation, whatsapp = AsyncMock(), AsyncMock()
    whatsapp.send.return_value = "remote-id"

    async def handle(*_):
        await asyncio.sleep(0.05)  # slow inference: the dots must be refreshed meanwhile
        return {}, [{"type": "text", "text": {"body": "résumé"}}], None

    conversation.handle.side_effect = handle
    await process_once(store, conversation, whatsapp)
    refreshes = whatsapp.typing.await_count
    assert refreshes >= 2
    assert {call.args for call in whatsapp.typing.await_args_list} == {("wamid.voice",)}
    whatsapp.send.assert_awaited_once()  # the reply only, no written acknowledgement
    await asyncio.sleep(0.03)
    assert whatsapp.typing.await_count == refreshes  # stopped once processing ended
    store.close()


@pytest.mark.asyncio
async def test_typing_reactivates_after_each_provider_window(monkeypatch):
    import bot_wumtaaba.main as main

    elapsed = 0.0
    active_until = 0.0
    gaps = []
    whatsapp = AsyncMock()

    async def typing(message_id):
        nonlocal active_until
        if elapsed >= active_until:  # an early request succeeds but has no effect
            gaps.append(elapsed - active_until)
            active_until = elapsed + 25

    async def advance(seconds):
        nonlocal elapsed
        elapsed += seconds
        if elapsed >= 360:
            raise asyncio.CancelledError

    whatsapp.typing.side_effect = typing
    monkeypatch.setattr(main.asyncio, "sleep", advance)
    with pytest.raises(asyncio.CancelledError):
        await main.keep_typing(whatsapp, "wamid.voice")
    assert len(gaps) == whatsapp.typing.await_count
    assert max(gaps) <= 0.5
    assert active_until >= 360  # a multi-step voice job can exceed one provider timeout


@pytest.mark.asyncio
async def test_stalled_typing_request_is_replaced_during_voice_processing(monkeypatch):
    import bot_wumtaaba.main as main

    monkeypatch.setattr(main, "TYPING_RETRY_SECONDS", 0.01)
    monkeypatch.setattr(main, "TYPING_REQUEST_TIMEOUT_SECONDS", 0.01)
    whatsapp = AsyncMock()
    refreshed = asyncio.Event()

    async def typing(message_id):
        if whatsapp.typing.await_count == 1:
            await asyncio.Event().wait()  # stalled request to Meta
        refreshed.set()

    whatsapp.typing.side_effect = typing
    task = asyncio.create_task(main.keep_typing(whatsapp, "wamid.voice"))
    try:
        await asyncio.wait_for(refreshed.wait(), timeout=1)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert whatsapp.typing.await_count >= 2


@pytest.mark.asyncio
async def test_failed_typing_never_blocks_the_voice(make_store):
    store = make_store()
    store.enqueue("voice", "user", {"type": "audio", "id": "wamid.voice"})
    conversation, whatsapp = AsyncMock(), AsyncMock()
    whatsapp.typing.side_effect = httpx.ConnectError("meta down")
    conversation.handle.return_value = ({}, [{"type": "text", "text": {"body": "résumé"}}], None)
    whatsapp.send.return_value = "remote-id"
    await process_once(store, conversation, whatsapp)
    conversation.handle.assert_awaited_once()
    store.close()


@pytest.mark.asyncio
async def test_text_messages_get_no_acknowledgement(make_store):
    store = make_store()
    store.enqueue("text", "user", {"type": "text", "text": {"body": "Bonjour"}})
    conversation, whatsapp = AsyncMock(), AsyncMock()
    conversation.handle.return_value = ({}, [], None)
    await process_once(store, conversation, whatsapp)
    whatsapp.typing.assert_not_awaited()
    whatsapp.send.assert_not_awaited()
    store.close()


def test_outbox_expiry_based_on_whatsapp_timestamp(make_store):
    store = make_store()
    original_time = int(time.time()) - 7200
    store.enqueue("id", "user", {"timestamp": str(original_time)})
    store.claim_inbox()
    store.finish_inbox("id", "user", {}, [{"type": "text"}])
    assert store.claim_outbox()["created_at"] == original_time
    store.close()


def test_v2_archives_ignored_and_delivery_callbacks(settings):
    with TestClient(create_app(settings, run_worker=False)) as client:
        post(client, payload(sender="22670000099", msg_id="unknown"))
        store = client.app.state.store
        row = store.db.execute("SELECT status,text FROM messages WHERE id='in:unknown'").fetchone()
        assert tuple(row.values()) == ("ignored", "menu")
        data = payload()
        value = data["entry"][0]["changes"][0]["value"]
        value.pop("messages")
        value["statuses"] = [{"id": "out-remote", "status": "delivered", "timestamp": str(int(time.time()))}]
        assert post(client, data).status_code == 200
        assert post(client, data).status_code == 200
        assert store.db.execute("SELECT COUNT(*) FROM delivery_events").fetchone()[0] == 1


@pytest.mark.parametrize("command", ["STOP", "REFUSER WT-ABC"])
def test_optout_not_lost_to_hourly_limit(settings, command):
    settings.max_messages_per_hour = 1
    with TestClient(create_app(settings, run_worker=False)) as client:
        post(client, payload(msg_id="first"))
        data = payload(msg_id="opt-out")
        data["entry"][0]["changes"][0]["value"]["messages"][0]["text"]["body"] = command
        post(client, data)
        assert client.app.state.store.db.execute(
            "SELECT status FROM inbox WHERE id='opt-out'"
        ).fetchone()[0] == "pending"


@pytest.mark.asyncio
async def test_global_disabled_blocks_already_queued_reminder(settings, make_store):
    store = make_store()
    store.enqueue("request", "22670000000", {"type": "text"})
    store.claim_inbox()
    store.finish_inbox("request", "22670000000", {}, [{"type": "text", "text": {"body": "rappel"}}])
    with store.db:
        store.db.execute("UPDATE outbox SET category='reminder'")
    settings.reminder_enabled = False
    whatsapp = AsyncMock()
    await process_once(store, AsyncMock(), whatsapp, settings=settings)
    whatsapp.send.assert_not_awaited()
    assert store.db.execute("SELECT status FROM outbox").fetchone()[0] == "failed"
    store.close()


def test_public_access_accepts_new_sender_and_keeps_limits(settings):
    settings.public_access = True
    settings.allowed_senders = ''
    settings.max_messages_per_hour = 1
    settings.validate_live()
    with TestClient(create_app(settings, run_worker=False)) as client:
        assert post(client, payload(sender='22670000099', msg_id='public')).status_code == 200
        store = client.app.state.store
        assert store.db.execute("SELECT status FROM inbox WHERE id='public'").fetchone()[0] == 'pending'
        post(client, payload(sender='22670000099', msg_id='limited'))
        assert store.db.execute("SELECT status FROM messages WHERE id='in:limited'").fetchone()[0] == 'ignored'
        assert client.post('/webhook', json=payload(sender='22670000098')).status_code == 403
        post(client, payload(sender='22670000098', phone='wrong', msg_id='wrong-phone'))
        assert store.db.execute("SELECT COUNT(*) FROM inbox WHERE id='wrong-phone'").fetchone()[0] == 0
